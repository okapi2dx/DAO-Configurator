"""Build fixed turntable profiles by patching the original OEM sensor paths.

These profiles select existing sensor/axis code at build time. They have no
Configurator SET handler, no new EEPROM record, and no runtime profile switch.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile

from verify_oem_integration import load_hex, ranges


ROOT = Path(__file__).resolve().parent
STOCK_HASH = "fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c"
PROFILES = (
    ("analog", False, 1), ("analog", True, 1),
    ("analog", False, 2), ("analog", True, 2),
    ("analog", False, 3), ("analog", True, 3),
    ("analog", False, 4), ("analog", True, 4),
    *(("analog", reverse, gain) for gain in range(5, 11) for reverse in (False, True)),
    ("digital", False, 1), ("digital", True, 1),
)
APP_END = 0x3F40
UPDATER_IMAGE_BYTES = 0x4000
AXIS_PATCH_ADDRESSES = set(range(0x1A13, 0x1A13 + 30)) | set(range(0x1AB3, 0x1AB3 + 30))
STOCK_USB_PATH_RANGES = ((0x227F, 0x2374), (0x325C, 0x3270), (0x360E, 0x3622))
STOCK_I2C_UPDATE_ENTRY = (0x251A, 0x252A)
RELEASE_THRESHOLD_ADDRESS = 0x2CB1
REVERSAL_THRESHOLD_ADDRESSES = (0x19FC, 0x1A9B)
DIGITAL_RELEASE_ADDRESS = 0x2CE8
DIGITAL_RELEASE_STOCK = bytes.fromhex("78 86 E6")
DIGITAL_RELEASE_FIXED = bytes.fromhex("74 01 00")
ANALOG_RELEASE_FIXED = bytes.fromhex("74 00 00")

def profile_patch_addresses(mode, hold_ticks=None, reversal_pulses=None, *, fixed_analog_axis=False):
    addresses = set(AXIS_PATCH_ADDRESSES)
    if mode == "digital" or fixed_analog_axis:
        addresses.update(range(DIGITAL_RELEASE_ADDRESS, DIGITAL_RELEASE_ADDRESS + 3))
    if hold_ticks is not None:
        addresses.add(RELEASE_THRESHOLD_ADDRESS)
    if reversal_pulses is not None:
        addresses.update(REVERSAL_THRESHOLD_ADDRESSES)
    return addresses


STOCK_TT_ISR_RANGES = ((0x19A8, 0x1A13), (0x1A31, 0x1AB3))


def stock_usb_paths_preserved(stock: dict[int, int], candidate: dict[int, int]) -> bool:
    """Compare the stock mode-2 FIFO, dispatch, and five-byte FIFO byte-for-byte."""
    return all(address in stock and candidate.get(address) == stock[address]
               for start, end in STOCK_USB_PATH_RANGES
               for address in range(start, end))


def stock_i2c_update_entry_preserved(stock: dict[int, int], candidate: dict[int, int]) -> bool:
    """Protect the OEM EEPROM update entry while its side effects remain unqualified."""
    start, end = STOCK_I2C_UPDATE_ENTRY
    return all(address in stock and candidate.get(address) == stock[address]
               for address in range(start, end))


def stock_tt_isr_paths_preserved(stock: dict[int, int], candidate: dict[int, int], reversal_pulses=None) -> bool:
    """Protect OEM TT state paths, allowing only the selected reversal operands."""
    expected = {}
    if reversal_pulses is not None:
        if type(reversal_pulses) is not int or not 1 <= reversal_pulses <= 254:
            return False
        for address in REVERSAL_THRESHOLD_ADDRESSES:
            if (stock.get(address - 1), stock.get(address)) != (0x76, 2):
                return False
            expected[address] = reversal_pulses
    return all(address in stock and candidate.get(address) == expected.get(address, stock[address])
               for start, end in STOCK_TT_ISR_RANGES
               for address in range(start, end))


def stock_tt_timer_paths_preserved(stock, candidate, mode, hold_ticks=None, *, fixed_analog_axis=False):
    """Verify the complete Timer0 ISR with the selected axis release and hold operands."""
    if bytes(stock.get(i, 0) for i in range(DIGITAL_RELEASE_ADDRESS, DIGITAL_RELEASE_ADDRESS + 3)) != DIGITAL_RELEASE_STOCK:
        return False
    release = DIGITAL_RELEASE_FIXED if mode == "digital" else ANALOG_RELEASE_FIXED if fixed_analog_axis else ()
    expected = dict(enumerate(release, DIGITAL_RELEASE_ADDRESS))
    if hold_ticks is not None:
        if mode != "digital" or not 0 <= hold_ticks <= 255 or stock.get(RELEASE_THRESHOLD_ADDRESS) != 10:
            return False
        expected[RELEASE_THRESHOLD_ADDRESS] = hold_ticks
    return all(i in stock and candidate.get(i) == expected.get(i, stock[i]) for i in range(0x2C82, 0x2D02))


def digest(blob: bytes) -> str:
    return hashlib.sha256(blob).hexdigest()


def publish_profile(destination: Path, hex_bytes: bytes, report: dict) -> None:
    """Publish the two audited artifacts, restoring prior files on write errors."""
    if destination.suffix.lower() != ".hex":
        raise ValueError("profile output must have a .hex extension")
    sidecar = destination.with_suffix(".json")
    targets = (destination, sidecar)
    contents = (hex_bytes, (json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    originals = tuple(target.read_bytes() if target.exists() else None for target in targets)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        staging = Path(directory)
        pending = []
        for index, content in enumerate(contents):
            candidate = staging / f"pending-{index}"
            candidate.write_bytes(content)
            pending.append(candidate)
        attempted = []
        try:
            for target, candidate in zip(targets, pending):
                attempted.append(target)
                os.replace(candidate, target)
        except OSError:
            rollback_errors = []
            for target in reversed(attempted):
                previous = originals[targets.index(target)]
                try:
                    if previous is None:
                        target.unlink(missing_ok=True)
                    else:
                        restore = staging / f"restore-{targets.index(target)}"
                        restore.write_bytes(previous)
                        os.replace(restore, target)
                except OSError as exc:
                    rollback_errors.append(f"{target.name}: {exc}")
            if rollback_errors:
                raise RuntimeError("profile publish rollback failed: " + ", ".join(rollback_errors))
            raise


def updater_records(stock: bytes, image: dict[int, int]) -> bytes:
    """Patch OEM data records in place, preserving record order and line endings."""
    lines = []
    for line in stock.splitlines(keepends=True):
        record = line.rstrip(b"\r\n")
        raw = bytes.fromhex(record[1:].decode("ascii"))
        count, address, kind = raw[0], int.from_bytes(raw[1:3], "big"), raw[3]
        if kind not in (0, 1):
            raise ValueError("OEM updater input contains a record other than data or EOF")
        data = bytes(image[i] for i in range(address, address + count))
        if data != raw[4:-1]:
            body = raw[:4] + data
            updated = body + bytes((-sum(body) & 0xff,))
            line = b":" + updated.hex().upper().encode("ascii") + line[len(record):]
        lines.append(line)
    return b"".join(lines)


def fixed_axis_image(stock: dict[int, int], mode: str, reverse: bool, gain: int, *,
                     fixed_analog_axis=False) -> dict[int, int]:
    image = dict(stock)

    def replace(address, expected, replacement):
        if (len(expected) != len(replacement) or address + len(expected) > APP_END
                or tuple(image.get(address + i) for i in range(len(expected))) != tuple(expected)):
            raise ValueError(f"unexpected OEM axis instructions at 0x{address:04X}")
        image.update(enumerate(replacement, address))

    paths = ((0x1A13, 0x06, 0x16, 0x7F), (0x1AB3, 0x16, 0x06, 0x80))
    for base, normal, opposite, digital_axis in paths:
        if mode == "digital" or fixed_analog_axis:
            # Select the native axis arm without touching the USB mode in IRAM.
            replace(base + 2, b"\x78\x86\xe6\xff", bytes((0x74, int(mode == "digital"), 0xFF, 0)))
        if mode == "digital":
            if reverse:
                # Exchange the two stock axis values for opposite directions.
                replace(base + 17, (0x78, 0x8B, 0x76, digital_axis),
                        (0x78, 0x8B, 0x76, 0xFF - digital_axis))
            continue
        normal_step = opposite if reverse else normal
        if gain == 1:
            if reverse:
                replace(base + 10, (normal,), (normal_step,))
            continue
        # A already contains the mode. JNZ and CJNE leave it intact, so
        # dropping both MOV A,R7 instructions frees one byte per analog arm.
        # All arms still join the same OEM continuation at base + 30.
        stock_dispatch = (
            0x70, 0x05,                                 # JNZ to mode 1 check
            0x78, 0x8B, normal, 0x80, 0x11,             # mode 0 step and exit
            0xEF, 0xB4, 0x01, 0x06,                    # MOV A,R7; CJNE A,#1
            0x78, 0x8B, 0x76, digital_axis, 0x80, 0x07, # mode 1 axis and exit
            0xEF, 0xB4, 0x02, 0x03,                    # MOV A,R7; CJNE A,#2
            0x78, 0x8B, opposite,                      # mode 2 step
        )
        if gain == 2:
            fixed_dispatch = (
                0x70, 0x06,
                0x78, 0x8B, normal_step, normal_step, 0x80, 0x10,
                0xB4, 0x01, 0x06,
                0x78, 0x8B, 0x76, digital_axis, 0x80, 0x07,
                0xB4, 0x02, 0x04,
                0x78, 0x8B, opposite, opposite,
            )
        else:
            # Share the axis pointer across all three modes. Unknown modes
            # never write through it. The OEM continuation reloads R0 first.
            if bytes(image[base + i] for i in (30, 31)) != b"\x78\x83":
                raise ValueError("OEM axis continuation no longer reloads R0")
            def axis_step(opcode):
                if gain <= 4:
                    return (opcode,) * gain + (0x00,) * (4 - gain)
                # MOV A,@R0; ADD A,#signed_step; MOV @R0,A.
                # The continuation reloads A and restores PSW at RETI.
                delta = gain if opcode == 0x06 else -gain
                return (0xE6, 0x24, delta & 0xFF, 0xF6)

            if gain > 4 and image[base + 32] != 0xE6:
                raise ValueError("OEM continuation no longer reloads A")
            fixed_dispatch = (
                0x78, 0x8B, 0x70, 0x06,                       # axis pointer; JNZ check 1
                *axis_step(normal_step), 0x80, 0x0E,
                0xB4, 0x01, 0x04, 0x76, digital_axis, 0x80, 0x07,
                0xB4, 0x02, 0x04, *axis_step(opposite),
            )
        replace(base + 6, stock_dispatch, fixed_dispatch)
    if mode == "digital":
        # Match the forced mode-1 sensor dispatch when Timer0 expires.
        # Preserve the stored mode and the alternate Timer0 branch.
        replace(DIGITAL_RELEASE_ADDRESS, DIGITAL_RELEASE_STOCK, DIGITAL_RELEASE_FIXED)
    elif fixed_analog_axis:
        replace(DIGITAL_RELEASE_ADDRESS, DIGITAL_RELEASE_STOCK, ANALOG_RELEASE_FIXED)
    return image


def build(mode: str, reverse: bool, gain: int, deadzone: int | None, hold: int | None, destination: Path, *,
          hold_ticks: int | None = None, reversal_pulses: int | None = None, fixed_analog_axis=False) -> dict:
    if deadzone is not None or hold is not None:
        raise ValueError("deadzone/hold settings are not implemented; OEM behavior is retained")
    if fixed_analog_axis and mode != "analog":
        raise ValueError("fixed-analog-axis requires analog mode")
    if hold_ticks is not None and (mode != "digital" or type(hold_ticks) is not int or not 0 <= hold_ticks <= 255):
        raise ValueError("hold-ticks requires digital mode and an integer from 0 to 255")
    if reversal_pulses is not None and (type(reversal_pulses) is not int or not 1 <= reversal_pulses <= 254):
        raise ValueError("reversal-pulses requires an integer from 1 to 254")
    key = (mode, reverse, gain)
    if key not in PROFILES:
        raise ValueError("this mode/reverse/gain combination has no audited OEM runtime")
    if destination.suffix.lower() != ".hex":
        raise ValueError("profile output must have a .hex extension")
    reserved_names = {
        f"SS001_FIXED_{profile_mode.upper()}_{'REVERSE' if profile_reverse else 'NORMAL'}_{profile_gain}X_OFFLINE.hex".lower():
        (profile_mode, profile_reverse, profile_gain)
        for profile_mode, profile_reverse, profile_gain in PROFILES
    }
    if (destination.name.lower() in reserved_names
            and reserved_names[destination.name.lower()] != key):
        raise ValueError("audited profile filename conflicts with selected fixed settings")
    if (hold_ticks is not None or reversal_pulses is not None) and destination.name.lower() in reserved_names:
        raise ValueError("custom threshold requires a separate output filename")
    if fixed_analog_axis and destination.name.lower() in reserved_names:
        raise ValueError("fixed analog axis requires a separate output filename")
    stock_path = ROOT / "stock" / "SS001_v1.23.hex"
    if destination.resolve() == stock_path.resolve():
        raise ValueError("output path would replace the OEM source HEX")
    stock_bytes = stock_path.read_bytes()
    if digest(stock_bytes) != STOCK_HASH:
        raise ValueError("stock HEX fingerprint mismatch")
    stock = load_hex(stock_path)
    if not stock or max(stock) >= UPDATER_IMAGE_BYTES:
        raise ValueError("OEM image exceeds 16KiB updater transfer window")
    image = fixed_axis_image(stock, mode, reverse, gain, fixed_analog_axis=fixed_analog_axis)
    if hold_ticks is not None:
        if bytes(stock.get(i, 0) for i in range(RELEASE_THRESHOLD_ADDRESS - 1, RELEASE_THRESHOLD_ADDRESS + 1)) != b"\x94\x0a":
            raise ValueError("unexpected OEM timer threshold instruction")
        image[RELEASE_THRESHOLD_ADDRESS] = hold_ticks
    if reversal_pulses is not None:
        for address in REVERSAL_THRESHOLD_ADDRESSES:
            if (stock.get(address - 1), stock.get(address)) != (0x76, 2):
                raise ValueError("unexpected OEM reversal threshold instruction")
            image[address] = reversal_pulses
    if not image or max(image) >= UPDATER_IMAGE_BYTES:
        raise ValueError("fixed profile exceeds 16KiB updater transfer window")
    changed = sorted(address for address in stock.keys() & image.keys() if stock[address] != image[address])
    added = sorted(image.keys() - stock.keys())
    removed = sorted(stock.keys() - image.keys())
    allowed = profile_patch_addresses(mode, hold_ticks, reversal_pulses, fixed_analog_axis=fixed_analog_axis)
    if removed or added or set(changed) - allowed:
        raise ValueError("fixed profile changed OEM address coverage or bytes outside audited TT paths")
    if not stock_usb_paths_preserved(stock, image):
        raise ValueError("fixed profile changed stock USB mode dispatch or FIFO paths")
    if not stock_i2c_update_entry_preserved(stock, image):
        raise ValueError("fixed profile changed stock I2C update entry")
    if not stock_tt_isr_paths_preserved(stock, image, reversal_pulses):
        raise ValueError("fixed profile changed stock TT interrupt or state path")
    if not stock_tt_timer_paths_preserved(stock, image, mode, hold_ticks, fixed_analog_axis=fixed_analog_axis):
        raise ValueError("fixed profile changed unaudited stock Timer0 instructions")
    output_bytes = updater_records(stock_bytes, image)
    if len(output_bytes) != len(stock_bytes):
        raise ValueError("fixed profile changed OEM updater HEX file length")
    stock_lines = stock_bytes.splitlines(keepends=True)
    output_lines = output_bytes.splitlines(keepends=True)
    if len(stock_lines) != len(output_lines) or any(
        old[:9] != new[:9] or old[len(old.rstrip(b'\r\n')):] != new[len(new.rstrip(b'\r\n')):]
        for old, new in zip(stock_lines, output_lines)
    ):
        raise ValueError("fixed profile changed OEM updater record layout")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as directory:
        staged = Path(directory) / "profile.hex"
        staged.write_bytes(output_bytes)
        if load_hex(staged) != image:
            raise ValueError("serialized profile differs from fixed axis image")
    report = {
        "profile": {"mode": mode, "reverse": reverse, "gain": gain, "deadzone": "OEM unchanged", "hold_ms": "unqualified" if hold_ticks is not None else "OEM unchanged",
                    "hold_ticks": hold_ticks if hold_ticks is not None else "OEM unchanged"},
        "sha256": digest(output_bytes),
        "stock_sha256": STOCK_HASH,
        "updater_record_types": [0, 1],
        "stock_recorded_bytes": len(stock),
        "candidate_recorded_bytes": len(image),
        "application_rom_limit_bytes": APP_END,
        "updater_transfer_window_bytes": UPDATER_IMAGE_BYTES,
        "stock_application_recorded_bytes": sum(address < APP_END for address in stock),
        "candidate_application_recorded_bytes": sum(address < APP_END for address in image),
        "stock_updater_trailer_recorded_bytes": sum(address >= APP_END for address in stock),
        "candidate_updater_trailer_recorded_bytes": sum(address >= APP_END for address in image),
        "additional_recorded_bytes": len(image) - len(stock),
        "updater_hex_file_bytes": len(output_bytes),
        "changed_stock_ranges": ranges(changed),
        "added_ranges": ranges(added),
        "omitted_stock_bytes": 0,
        "offline_axis_experiments": "OEM axis branch patch" if changed else "stock axis branch",
        "axis_hook_preserves_oem_mode_1": mode == "analog" and not fixed_analog_axis,
        "stock_usb_fifo_paths_byte_identical": True,
        "stock_i2c_update_entry_byte_identical": True,
        "stock_tt_isr_paths_byte_identical": reversal_pulses in (None, 2),
        "stock_tt_timer_paths_verified": True,
        "digital_timer_release_forced": mode == "digital",
        "configurator_write_supported": False,
        "settings_persistence_supported": False,
        "deadzone_runtime_supported": False,
        "hold_runtime_supported": False,
        "hold_ticks_fixed": hold_ticks is not None,
        "hardware_validated": False,
        "flash_ready": False,
    }
    if reversal_pulses is not None:
        report["profile"]["reversal_pulses"] = reversal_pulses
        report["stock_tt_isr_paths_verified"] = True
    if fixed_analog_axis:
        report["profile"]["axis_dispatch"] = "fixed analog"
    publish_profile(destination, output_bytes, report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("analog", "digital"), default="analog")
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--fixed-analog-axis", action="store_true")
    parser.add_argument("--gain", type=int, choices=range(1, 11), default=1)
    parser.add_argument("--deadzone", type=int, default=None)
    parser.add_argument("--hold-ms", type=int, default=None)
    parser.add_argument("--hold-ticks", type=int, choices=range(256), default=None,
                        help="Offline digital Timer0 C1-set threshold; release on threshold+1 IRQs, physical ms unqualified")
    parser.add_argument("--reversal-pulses", type=int, choices=range(1, 255), default=None,
                        help="Qualified OEM sensor samples required after direction reversal; not angular deadzone")
    parser.add_argument("--output", type=Path, default=ROOT / "build" / "SS001_TT_OEM_FIXED_OFFLINE_ONLY.hex")
    args = parser.parse_args()
    try:
        report = build(args.mode, args.reverse, args.gain, args.deadzone, args.hold_ms, args.output,
                       hold_ticks=args.hold_ticks, reversal_pulses=args.reversal_pulses,
                       fixed_analog_axis=args.fixed_analog_axis)
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
