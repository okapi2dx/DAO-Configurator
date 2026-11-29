"""Measure the offline TT runtime with motion/EP0 included in an SDCC link.

Uses a simulated EEPROM and synthetic entry point. This cannot qualify OEM
placement, USB receive handling, physical I2C or interrupt ownership.
"""
import json
import re
import subprocess
import tempfile
from pathlib import Path

from audit_linked_tt_rom import FIRMWARE, HARNESS
from rom_component_budget import COMPONENTS, locate_sdcc, parse_rel_areas
from rom_gate import STOCK, audit


ROOT = Path(__file__).resolve().parent
MOTION = ROOT.parent / "outputs" / "ss001-firmware" / "src"
EXTRA = (
    FIRMWARE / "tt_ep0.c", FIRMWARE / "tt_runtime.c",
    FIRMWARE / "tt_small_motion.c",
)
INTEGRATED_COMPONENTS = tuple(name for name in COMPONENTS if name != "tt_feature_service")
FLAGS = ("-DSS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE", "-DSS001_COMPACT_IDATA_STATE",
         "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_IDATA_BUFFER",
         "-DSS001_TT_SMALL_RUNTIME_SINGLETON")
EXTENDED_HARNESS = HARNESS.replace(
    '#include "tt_feature_service.h"',
    '#include "tt_feature_service.h"\n#include "tt_runtime.h"\n#include "tt_ep0.h"',
).replace(
    'volatile uint8_t result;',
    'volatile uint8_t result;\n#define runtime tt_small_state\nstatic uint8_t setup[8];',
).replace(
    'static uint8_t TT_BUFFER emulated_slots',
    'static uint8_t __xdata emulated_slots',
).replace(
    '    result = tt_feature_set(transfer, TT_HID_PAYLOAD_SIZE);\n'
    '    result = tt_feature_get(transfer, TT_HID_PAYLOAD_SIZE);',
    '    result = tt_runtime_get(transfer, TT_HID_PAYLOAD_SIZE);',
).replace(
    '    for (;;) {}',
    '    result = tt_runtime_restore(&runtime, 127);\n'
    '    result = tt_runtime_save(&runtime, transfer, TT_HID_PAYLOAD_SIZE);\n'
    '    result = tt_runtime_step(&runtime, 1, 1, transfer, transfer + 1);\n'
    '    result = tt_ep0_route(setup);\n'
    '    result = tt_ep0_prepare_get(setup, transfer, TT_HID_PAYLOAD_SIZE);\n'
    '    result = tt_ep0_complete_set(setup, transfer, TT_HID_PAYLOAD_SIZE, 1, &runtime);\n'
    '    for (;;) {}',
)


def link_mock(folder: Path, harness_source: str):
    sdcc = locate_sdcc()
    sources = [*(FIRMWARE / f"{name}.c" for name in INTEGRATED_COMPONENTS), *EXTRA]
    harness = folder / "full_tt_harness.c"
    harness.write_text(harness_source, encoding="ascii")
    rels = []
    sizes = {}
    for source in [*sources, harness]:
        rel = folder / (source.stem + ".rel")
        command = [sdcc, "-mmcs51", "--model-small", "--opt-code-size",
                   *FLAGS, "-I" + str(FIRMWARE), "-I" + str(MOTION),
                   "-c", "-o", str(rel), str(source)]
        subprocess.run(command, cwd=folder, capture_output=True,
                       text=True, check=True, timeout=45)
        sizes[source.stem] = parse_rel_areas(rel.read_text(encoding="ascii"))["CSEG"]
        rels.append(rel)
    target = folder / "full_tt_harness.ihx"
    subprocess.run([sdcc, "-mmcs51", "--model-small", "--code-size", "0x3F40",
                    "-o", str(target), *(str(rel) for rel in rels)],
                   cwd=folder, capture_output=True, text=True, check=True, timeout=45)
    return target, sizes


def measure():
    baseline = audit(STOCK)
    if not baseline["stock_identical"]:
        raise ValueError("stock ROM must remain unchanged")
    with tempfile.TemporaryDirectory(prefix="ss001-full-tt-link-") as temporary:
        folder = Path(temporary)
        target, sizes = link_mock(folder, EXTENDED_HARNESS)
        contents = target.with_suffix(".mem").read_text(encoding="utf-8", errors="replace")
        rom = re.search(r"ROM/EPROM/FLASH\s+0x[0-9A-Fa-f]+\s+0x[0-9A-Fa-f]+\s+(\d+)\s+\d+", contents)
        xram = re.search(r"EXTERNAL RAM\s+0x[0-9A-Fa-f]+\s+0x[0-9A-Fa-f]+\s+(\d+)\s+\d+", contents)
        stack = re.search(r"Stack starts at:\s*(0x[0-9A-Fa-f]+).*?with (\d+) bytes available", contents)
        if not (rom and xram and stack):
            raise ValueError("unrecognized SDCC memory report")
        linked = int(rom[1])
        link_map = target.with_suffix(".map").read_text(encoding="ascii")
        sections = {}
        for section in ("CSEG", "CONST"):
            entry = re.search(rf"^{section}\s+[0-9A-Fa-f]+\s+[0-9A-Fa-f]+\s+=\s+(\d+)\. bytes",
                              link_map, re.MULTILINE)
            if not entry:
                raise ValueError(f"missing SDCC {section} in map")
            sections[section] = int(entry[1])
        core = sum(sections.values()) - sizes["full_tt_harness"]
    return {
        "component_cseg_bytes": sizes,
        "mock_runtime_memory_space": "data",
        "mock_feature_buffer_memory_space": "idata",
        "linked_full_mock_rom_bytes": linked,
        "linked_mock_cseg_and_const_bytes": sum(sections.values()),
        # CSEG and CONST include link support retained by the mock. OEM startup
        # and the mock I/O adapter are excluded from this counting estimate.
        "estimated_core_without_mock_startup_or_harness_bytes": core,
        "estimated_core_margin_in_unrecorded_span_bytes": (
            baseline["stock_largest_unrecorded_span_bytes"] - core
        ),
        "illustrative_rom_without_mock_harness_bytes": linked - sizes["full_tt_harness"],
        "illustrative_rom_without_entire_tt_motion_component_bytes": linked - sizes["tt_small_motion"],
        "illustrative_over_span_even_without_tt_motion_bytes": (
            linked - sizes["tt_small_motion"] - baseline["stock_largest_unrecorded_span_bytes"]
        ),
        "illustrative_rom_without_motion_or_test_harness_bytes": (
            linked - sizes["tt_small_motion"] - sizes["full_tt_harness"]
        ),
        "illustrative_over_span_without_motion_or_test_harness_bytes": (
            linked - sizes["tt_small_motion"] - sizes["full_tt_harness"]
            - baseline["stock_largest_unrecorded_span_bytes"]
        ),
        "linked_full_mock_xram_bytes": int(xram[1]),
        "linked_full_mock_stack_start": stack[1],
        "linked_full_mock_stack_available_bytes": int(stack[2]),
        "linked_full_mock_internal_ram_exhausted": "No spare internal RAM space left." in contents,
        "oem_largest_unrecorded_span_bytes": baseline["stock_largest_unrecorded_span_bytes"],
        "illustrative_over_span_bytes": linked - baseline["stock_largest_unrecorded_span_bytes"],
        "real_oem_usb_i2c_irq_integrated": False,
        "real_oem_rom_placement_verified": False,
        "flash_ready": False,
    }


if __name__ == "__main__":
    result = measure()
    destination = ROOT / "build" / "full-tt-rom-feasibility.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
