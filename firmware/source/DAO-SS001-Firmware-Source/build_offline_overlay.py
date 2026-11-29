"""Link the compact core at the OEM gap and merge it for offline inspection."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from audit_full_tt_rom import EXTRA, FIRMWARE, FLAGS, INTEGRATED_COMPONENTS, MOTION, ROOT
from oem_inplace_patch import record
from rom_component_budget import locate_sdcc
from rom_gate import APP_END, STOCK, audit, parse_hex


def audit_updater_records(lines, expected):
    """Model the observed OEM record-writing path for supported records."""
    image = bytearray([0xff] * 0x4000)
    written = set()
    for index, line in enumerate(lines):
        if not line.startswith(":"):
            raise ValueError("invalid updater record header")
        try:
            data = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError("invalid updater record hex") from exc
        if len(data) < 5 or len(data) != data[0] + 5 or sum(data) % 256:
            raise ValueError("invalid updater record length or checksum")
        count = data[0]
        address = int.from_bytes(data[1:3], "big")
        kind = data[3]
        if kind == 1 and count == 0 and address == 0 and index == len(lines) - 1:
            break
        if kind != 0 or address + count > len(image):
            raise ValueError("unsupported OEM updater record")
        if written.intersection(range(address, address + count)):
            raise ValueError("overlapping OEM updater data records")
        written.update(range(address, address + count))
        image[address:address + count] = data[4:4 + count]
    else:
        raise ValueError("missing final EOF")
    desired = bytearray([0xff] * len(image))
    for address, value in expected.items():
        if address >= len(image):
            raise ValueError("image exceeds updater window")
        desired[address] = value
    if image != desired:
        raise ValueError("OEM record write model differs from intended image")


def ram_layout(symbols):
    """Compare linked IDATA with known OEM setup and TT data locations."""
    match = re.search(
        r"^ISEG\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+=",
        symbols, re.MULTILINE,
    )
    if not match:
        raise ValueError("ISEG missing from overlay map")
    start, size = (int(value, 16) for value in match.groups())
    setup = set(range(0x4A, 0x52))
    tt_state = {0x6A, 0x6D, 0x6E, 0x85, 0x86, 0x8B, 0x92, 0x93, 0xA8, 0xAA}
    occupied = set(range(start, start + size))
    return {"idata_start": start, "idata_size": size,
            "setup_overlap": sorted(occupied & setup),
            "tt_overlap": sorted(occupied & tt_state)}


def runtime_bank_overlap(symbols):
    state = re.search(r"^\s*([0-9A-Fa-f]+)\s+_tt_small_state\s", symbols, re.MULTILINE)
    end = re.search(r"^\s*([0-9A-Fa-f]+)\s+_tt_runtime_step_small_PARM_2\s",
                    symbols, re.MULTILINE)
    if not state or not end:
        raise ValueError("runtime state boundaries missing from overlay map")
    start = int(state[1], 16)
    stop = int(end[1], 16)
    if stop <= start:
        raise ValueError("invalid runtime state boundaries")
    return sorted(set(range(start, stop)) & set(range(0x08, 0x10)))


OVERLAY_START = 0x3798


def merge_overlay(destination, extra, *, feature_descriptor=False):
    """Stage an offline overlay with an optional normal-mode descriptor patch."""
    if destination.resolve() == STOCK.resolve():
        raise ValueError("cannot overwrite immutable OEM stock HEX")
    if not audit(STOCK)["stock_identical"]:
        raise ValueError("unexpected stock image")
    original = parse_hex(STOCK)
    if not extra:
        raise ValueError("empty overlay")
    if any(type(address) is not int or type(value) is not int or
           not 0 <= value <= 255 for address, value in extra.items()):
        raise ValueError("invalid overlay address or byte")
    first, last = min(extra), max(extra)
    if first != OVERLAY_START or last >= APP_END or original.keys() & extra.keys():
        raise ValueError(f"overlay outside OEM gap: {first:04x}..{last:04x}")
    if len(extra) != last - first + 1:
        raise ValueError("overlay contains unrecorded holes")
    merged = original | extra
    if feature_descriptor:
        from oem_tt_descriptor import patch_descriptor

        merged.update(patch_descriptor(merged, max(extra) + 1))
    stock_lines = STOCK.read_text(encoding="ascii").splitlines()
    # The OEM updater's parser has not been shown to implement extended
    # address records. All records here must address the first 64 KiB.
    if stock_lines[-1] != ":00000001FF":
        raise ValueError("unexpected stock EOF")
    if any(bytes.fromhex(line[1:])[3] != 0 for line in stock_lines[:-1]):
        raise ValueError("stock contains a non-data record before EOF")
    # Retain the stock record layout and replace descriptor-route bytes
    # in place. Append the linked ROM and descriptor in address order.
    lines = []
    for line in stock_lines[:-1]:
        data = bytes.fromhex(line[1:])
        start = int.from_bytes(data[1:3], "big")
        lines.append(record(start, bytes(merged[i] for i in range(start, start + data[0]))))
    end = max(merged.keys() - original.keys()) + 1
    for addr in range(OVERLAY_START, end, 16):
        lines.append(record(addr, bytes(merged[i] for i in range(addr, min(addr + 16, end)))))
    lines.append(stock_lines[-1])
    audit_updater_records(lines, merged)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "merged.hex"
        staged.write_text("\n".join(lines) + "\n", encoding="ascii")
        if parse_hex(staged) != merged:
            raise ValueError("merged HEX verification failed")
        if not audit(staged)["pass"]:
            raise ValueError("merged HEX changes reserved OEM updater bytes")
        staged.replace(destination)


def build(destination, *, fixed_config=None, fixed_output_only=False):
    if fixed_config is not None:
        from audit_paged_memory import link_paged_overlay

        sensitivity, deadzone, hold_ms, mode = fixed_config
        extra, report = link_paged_overlay(
            fixed_config=True, with_io=True, sensitivity=sensitivity,
            deadzone=deadzone, hold_ms=hold_ms, mode=mode,
            fixed_output_only=fixed_output_only)
        merge_overlay(destination, extra)
        print(f"offline fixed overlay: {len(extra)} bytes, "
              f"{APP_END - max(extra) - 1} bytes remaining")
        print(f"Experimental paged RAM: {report['paged_xram_bytes']} bytes; "
              "OEM hooks and RAM ownership unverified")
        return None
    if fixed_output_only:
        raise ValueError("fixed output-only requires fixed settings")
    compiler = locate_sdcc()
    sources = [EXTRA[-1], *(FIRMWARE / (name + ".c") for name in INTEGRATED_COMPONENTS),
               *EXTRA[:-1], ROOT / "offline_overlay_slots.c"]
    flags = list(FLAGS)
    with tempfile.TemporaryDirectory() as directory:
        folder = Path(directory)
        objects = []
        for index, source in enumerate(sources):
            command = [compiler, "--opt-code-size", *flags]
            if index:
                command.append("--acall-ajmp")
            subprocess.run([*command, "-I" + str(FIRMWARE), "-I" + str(MOTION),
                            "-c", str(source)], cwd=folder, check=True, capture_output=True)
            objects.append(source.stem + ".rel")
        subprocess.run([compiler, "--code-loc", hex(OVERLAY_START), "-o", "overlay.ihx", *objects],
                       cwd=folder, check=True, capture_output=True)
        extra = parse_hex(folder / "overlay.ihx")
        symbols = (folder / "overlay.map").read_text(encoding="ascii")
        memory = ram_layout(symbols)
        bank_overlap = runtime_bank_overlap(symbols)
        route_address = int(re.search(r"^C:\s+([0-9A-Fa-f]+)\s+_tt_ep0_route\s",
                                      symbols, re.MULTILINE)[1], 16)
    merge_overlay(destination, extra)
    print(f"offline overlay: {len(extra)} bytes, {OVERLAY_START:04X}..{max(extra):04X}, "
          f"{APP_END - max(extra) - 1} bytes remaining")
    if memory["setup_overlap"]:
        print("OEM SETUP/IDATA overlap: " +
              ", ".join(f"0x{address:02X}" for address in memory["setup_overlap"]))
    if memory["tt_overlap"]:
        print("OEM TT/IDATA overlap: " +
              ", ".join(f"0x{address:02X}" for address in memory["tt_overlap"]))
    if bank_overlap:
        print("OEM USB register bank 1/runtime overlap: " +
              ", ".join(f"0x{address:02X}" for address in bank_overlap))
    return route_address


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--paged-feature", action="store_true",
                        help="include the Feature descriptor and paged core with simulated storage")
    parser.add_argument("--fixed-sensitivity", type=int, choices=range(1, 11),
                        help="bake sensitivity 1..10 into the linked firmware")
    parser.add_argument("--fixed-deadzone", type=int, choices=range(0, 51),
                        help="bake deadzone 0..50 into the linked firmware")
    parser.add_argument("--fixed-hold-ms", type=int, choices=range(0, 256),
                        help="bake hold duration 0..255 ms into the linked firmware")
    parser.add_argument("--fixed-mode", type=int, choices=range(0, 4),
                        help="bake output mode 0..3 into the linked firmware")
    parser.add_argument("--fixed-output-only", action="store_true",
                        help="use the compact digital-output implementation")
    args = parser.parse_args()
    fixed_values = (args.fixed_sensitivity, args.fixed_deadzone,
                    args.fixed_hold_ms, args.fixed_mode)
    if any(value is not None for value in fixed_values) and any(value is None for value in fixed_values):
        parser.error("all four --fixed-* settings are required together")
    if args.fixed_output_only and (args.fixed_mode is None or not (args.fixed_mode & 1)):
        parser.error("--fixed-output-only requires a fixed digital mode (1 or 3)")
    if args.paged_feature and args.fixed_sensitivity is not None:
        parser.error("--paged-feature and fixed settings are separate build variants")
    if args.paged_feature:
        from audit_paged_memory import link_paged_overlay

        extra, report = link_paged_overlay()
        merge_overlay(args.destination, extra, feature_descriptor=True)
        print(f"offline paged core: {report['candidate_rom_bytes']} bytes plus Feature descriptor")
    else:
        build(args.destination,
              fixed_config=(fixed_values if args.fixed_sensitivity is not None else None),
              fixed_output_only=args.fixed_output_only)
        if args.fixed_sensitivity is not None:
            print("fixed settings:", ", ".join(str(value) for value in fixed_values))
