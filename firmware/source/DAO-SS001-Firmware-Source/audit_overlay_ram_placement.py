"""Measure overlay RAM placements against known OEM IRQ references.

Offline SDCC link and static evidence only. Indirect accesses, stack, and
nested interrupts remain unresolved.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

import audit_full_tt_rom as full
from audit_oem_iram_ownership import inspect
from build_offline_overlay import ram_layout
from rom_gate import STOCK, parse_hex

ROOT = Path(__file__).resolve().parent
DATA_STARTS = (0x08, 0x20, 0x28, 0x30, 0x40, 0x50, 0x58, 0x60, 0x68, 0x70)
IDATA_STARTS = (0x52, 0x80, 0x90, 0xb0)
STATE_SIZE = 16


def direct_data_layout(map_text, requested_start):
    """Bound linked direct DATA and compiler-overlay temporaries conservatively.

    SDCC can report DSEG with a zero area origin even with --data-loc 0x40,
    while its symbols are relocated to 0x40 and OSEG follows the allocation.
    The linker's OSEG end gives the upper bound for these direct allocations.
    """
    dseg = re.search(
        r"^DSEG\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+=",
        map_text, re.MULTILINE,
    )
    if not dseg:
        raise ValueError("DSEG missing from overlay map")
    oseg = re.search(
        r"^OSEG\s+([0-9A-Fa-f]+)\s+([0-9A-Fa-f]+)\s+=",
        map_text, re.MULTILINE,
    )
    if not oseg:
        raise ValueError("OSEG missing from overlay map")
    oseg_start, oseg_size = (int(value, 16) for value in oseg.groups())
    end = oseg_start + oseg_size
    if end < requested_start:
        raise ValueError("direct DATA ends before requested start")
    addresses = set(range(requested_start, end))
    return {
        "data_start": requested_start,
        "data_size": end - requested_start,
        "data_end_exclusive": end,
        "linker_dseg_area_start": int(dseg[1], 16),
        "linker_dseg_area_size": int(dseg[2], 16),
        "data_fits_direct_ram": end <= 0x80,
        "addresses": addresses,
    }


def audit():
    known = inspect()
    rom = parse_hex(STOCK)
    if bytes(rom.get(address, 0) for address in range(0x2453, 0x2456)) != bytes.fromhex("75 d0 08"):
        raise ValueError("OEM USB IRQ bank selection changed")
    irq_sites = {}
    for name, group in known["graph_entrypoints"].items():
        reads = group["explicit_direct_iram_read_addresses"]
        writes = group["explicit_direct_iram_write_addresses"]
        irq_sites[name] = {int(value, 16) for value in reads + writes}
    sources = [full.EXTRA[-1],
               *(full.FIRMWARE / (name + ".c") for name in full.INTEGRATED_COMPONENTS),
               *full.EXTRA[:-1], ROOT / "offline_overlay_slots.c"]
    results = []
    with tempfile.TemporaryDirectory(prefix="ss001-iram-layout-") as temporary:
        folder = Path(temporary)
        compiler = full.locate_sdcc()
        objects = []
        for index, source in enumerate(sources):
            command = [compiler, "--opt-code-size", *full.FLAGS]
            if index:
                command.append("--acall-ajmp")
            subprocess.run([*command, "-I" + str(full.FIRMWARE), "-I" + str(full.MOTION),
                            "-c", str(source)], cwd=folder, capture_output=True, check=True)
            objects.append(source.stem + ".rel")
        for data_start in DATA_STARTS:
            for idata_start in IDATA_STARTS:
                name = f"layout_{data_start:02x}_{idata_start:02x}"
                command = [compiler, "--code-loc", "0x3798",
                           "--data-loc", hex(data_start),
                           "--idata-loc", hex(idata_start), "-o", name + ".ihx", *objects]
                result = subprocess.run(command, cwd=folder, capture_output=True, text=True)
                entry = {"data_start_option": data_start, "idata_start_option": idata_start,
                         "link_success": result.returncode == 0}
                if result.returncode:
                    entry["link_error"] = result.stderr.strip().splitlines()[0]
                    results.append(entry)
                    continue
                map_text = (folder / (name + ".map")).read_text(encoding="ascii")
                state = re.search(r"^\s*([0-9A-Fa-f]+)\s+_tt_small_state\s",
                                  map_text, re.MULTILINE)
                if not state:
                    raise ValueError("missing state in link map")
                address = int(state[1], 16)
                next_parameter = re.search(
                    r"^\s*([0-9A-Fa-f]+)\s+_tt_runtime_step_small_PARM_2\s",
                    map_text, re.MULTILINE,
                )
                next_address = int(next_parameter[1], 16) if next_parameter else None
                if next_address != address + STATE_SIZE:
                    raise ValueError(
                        f"state allocation differs from expected {STATE_SIZE} bytes "
                        f"(DATA={data_start:02X}, IDATA={idata_start:02X}, "
                        f"state={address:02X}, next_parameter={next_address})"
                    )
                positions = set(range(address, address + STATE_SIZE))
                layout = ram_layout(map_text)
                direct_data = direct_data_layout(map_text, data_start)
                direct_addresses = direct_data["addresses"]
                idata_addresses = set(range(layout["idata_start"],
                                            layout["idata_start"] + layout["idata_size"]))
                if not positions <= direct_addresses:
                    raise ValueError("runtime state outside linked direct DATA footprint")
                entry.update({
                    "state_start": address,
                    "state_size": STATE_SIZE,
                    "state_irq_direct_overlaps": {
                        irq: sorted(positions & sites) for irq, sites in irq_sites.items()
                    },
                    "state_register_bank_1_overlap": sorted(positions & set(range(8, 16))),
                    "data_start": direct_data["data_start"],
                    "data_size": direct_data["data_size"],
                    "data_end_exclusive": direct_data["data_end_exclusive"],
                    "linker_dseg_area_start": direct_data["linker_dseg_area_start"],
                    "linker_dseg_area_size": direct_data["linker_dseg_area_size"],
                    "data_fits_direct_ram": direct_data["data_fits_direct_ram"],
                    "data_irq_direct_overlaps": {
                        irq: sorted(direct_addresses & sites) for irq, sites in irq_sites.items()
                    },
                    "data_register_bank_1_overlap": sorted(direct_addresses & set(range(8, 16))),
                    "data_idata_overlap": sorted(direct_addresses & idata_addresses),
                    "idata_register_bank_1_overlap": sorted(idata_addresses & set(range(8, 16))),
                    "data_setup_overlap": sorted(direct_addresses & set(range(0x4A, 0x52))),
                    "data_tt_overlap": sorted(direct_addresses & {0x6A, 0x6D, 0x6E}),
                    "idata_start": layout["idata_start"],
                    "idata_size": layout["idata_size"],
                    "idata_setup_overlap": layout["setup_overlap"],
                    "idata_tt_overlap": layout["tt_overlap"],
                    "stack_and_indirect_access_verified": False,
                })
                results.append(entry)
    return {"stock_sha256": known["stock_hex_sha256"], "placements": results,
            "hardware_qualified": False,
            "limitations": [
                "Explicit IRQ operands only. Indirect IRAM accesses and stack are unresolved.",
                "Direct DATA audit conservatively covers requested --data-loc through linked OSEG end, including compiler temporaries.",
                "The first register-bank overlap concerns the USB IRQ's verified PSW bank 1.",
                "Lower 128 bytes of 8051 DATA and IDATA address the same physical RAM.",
                "EEPROM, USB data stage and OEM hook are not linked."
            ]}


if __name__ == "__main__":
    report = audit()
    target = ROOT / "build" / "overlay-ram-placement-audit.json"
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print("placements:", len(report["placements"]))
    for entry in report["placements"]:
        if not entry["link_success"]:
            print(f"data={entry['data_start_option']:02X} idata={entry['idata_start_option']:02X} link failed")
            continue
        overlaps = sorted(set().union(*entry["state_irq_direct_overlaps"].values()))
        data_overlaps = sorted(set().union(*entry["data_irq_direct_overlaps"].values()))
        print(f"data={entry['data_start_option']:02X} idata={entry['idata_start_option']:02X} "
              f"state={entry['state_start']:02X} direct={','.join(f'{n:02X}' for n in overlaps)} "
              f"dseg={entry['data_start']:02X}+{entry['data_size']} "
              f"dseg_direct={','.join(f'{n:02X}' for n in data_overlaps)} "
              f"bank1={','.join(f'{n:02X}' for n in entry['data_register_bank_1_overlap'])} "
              f"direct_setup={','.join(f'{n:02X}' for n in entry['data_setup_overlap'])} "
              f"direct_tt={','.join(f'{n:02X}' for n in entry['data_tt_overlap'])} "
              f"idata_setup={','.join(f'{n:02X}' for n in entry['idata_setup_overlap'])} "
              f"idata_tt={','.join(f'{n:02X}' for n in entry['idata_tt_overlap'])}")
