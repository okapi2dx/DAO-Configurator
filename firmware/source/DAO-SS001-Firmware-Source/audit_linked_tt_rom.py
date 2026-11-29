"""Measure a linked SDCC 8051 TT service against the OEM ROM accounting.

A disposable mock slot driver and main() exercise the five current modules.
This is an isolated link: it does NOT link to OEM code, prove placement,
model real I2C/USB/TT IRQ, or approve use of unrecorded OEM addresses.
"""
import hashlib
import json
import re
import subprocess
import tempfile
from pathlib import Path

from rom_component_budget import COMPONENTS, locate_sdcc, parse_rel_areas
from rom_gate import STOCK, audit

ROOT = Path(__file__).resolve().parent
FIRMWARE = ROOT / "firmware"
REPORT = ROOT / "build" / "linked-tt-rom-feasibility.json"

# Intentionally realistic enough to keep save/read code reachable.
# This xdata mock omits I2C, physical write protection and USB completely.
HARNESS = r"""
#include "tt_feature_service.h"
#include "tt_persist.h"
static uint8_t TT_BUFFER emulated_slots[16];
static uint8_t TT_BUFFER transfer[TT_HID_PAYLOAD_SIZE];
volatile uint8_t result;
uint8_t tt_slot_read(uint8_t slot, uint8_t TT_BUFFER *data) {
    uint8_t index;
    if (slot > 1) return 0;
    for (index = 0; index < TT_RECORD_SIZE; ++index)
        data[index] = emulated_slots[slot * TT_RECORD_SIZE + index];
    return 1;
}
uint8_t tt_slot_write(uint8_t slot, const uint8_t TT_BUFFER *data) {
    uint8_t index;
    if (slot > 1) return 0;
    emulated_slots[slot * TT_RECORD_SIZE] = 0;
    for (index = 1; index < TT_RECORD_SIZE; ++index)
        emulated_slots[slot * TT_RECORD_SIZE + index] = data[index];
    emulated_slots[slot * TT_RECORD_SIZE] = data[0];
    return 1;
}
void main(void) {
    result = tt_feature_set(transfer, TT_HID_PAYLOAD_SIZE);
    result = tt_feature_get(transfer, TT_HID_PAYLOAD_SIZE);
    for (;;) {}
}
"""


def audit_link() -> dict:
    baseline = audit(STOCK)
    if not baseline["pass"] or not baseline["stock_identical"]:
        raise ValueError("OEM ROM baseline is not intact")
    sdcc = locate_sdcc()
    files = [FIRMWARE / f"{name}.c" for name in COMPONENTS]
    with tempfile.TemporaryDirectory(prefix="ss001-link-feasibility-") as temp:
        folder = Path(temp)
        harness = folder / "tt_link_harness.c"
        harness.write_text(HARNESS, encoding="ascii")
        rels = []
        code_segments = {}
        for source in [*files, harness]:
            rel = folder / (source.stem + ".rel")
            subprocess.run(
                [sdcc, "-mmcs51", "--model-small", "--opt-code-size",
                 "-I" + str(FIRMWARE), "-c", "-o", str(rel), str(source)],
                cwd=folder, capture_output=True, text=True,
                check=True, timeout=45,
            )
            rels.append(rel)
            code_segments[source.stem] = parse_rel_areas(
                rel.read_text(encoding="ascii"))["CSEG"]
        target = folder / "tt_link_harness.ihx"
        subprocess.run(
            [sdcc, "-mmcs51", "--model-small", "--code-size", "0x3F40",
             "-o", str(target), *(str(rel) for rel in rels)],
            cwd=folder, capture_output=True, text=True,
            check=True, timeout=45,
        )
        memory_report = (folder / "tt_link_harness.mem").read_text(
            encoding="utf-8", errors="replace",
        )
        rom = re.search(
            r"ROM/EPROM/FLASH\s+0x([0-9A-Fa-f]+)\s+0x([0-9A-Fa-f]+)\s+(\d+)\s+(\d+)",
            memory_report,
        )
        xram = re.search(
            r"EXTERNAL RAM\s+0x([0-9A-Fa-f]+)\s+0x([0-9A-Fa-f]+)\s+(\d+)\s+(\d+)",
            memory_report,
        )
        stack = re.search(
            r"Stack starts at:\s*(0x[0-9A-Fa-f]+) \(sp set to (0x[0-9A-Fa-f]+)\) with (\d+) bytes available",
            memory_report,
        )
        map_report = (folder / "tt_link_harness.map").read_text(
            encoding="utf-8", errors="replace",
        )
        dseg = re.search(
            r"^DSEG\s+[0-9A-Fa-f]{8}\s+[0-9A-Fa-f]{8}\s+=\s+(\d+)\. bytes",
            map_report, re.MULTILINE,
        )
        if not (rom and xram and stack and dseg):
            raise ValueError("SDCC .mem or .map format not recognized")
        linked_bytes = int(rom[3])
        xram_bytes = int(xram[3])
        if int(rom[2], 16) - int(rom[1], 16) + 1 != linked_bytes:
            raise AssertionError("ROM output not contiguous as expected")
        if linked_bytes <= sum(code_segments.values()):
            raise AssertionError("link overhead must be counted")
        if linked_bytes < code_segments["tt_link_harness"]:
            raise AssertionError("invalid linked size")
    return {
        "status": "PASS",
        "oem_hex_sha256": baseline["stock_sha256"],
        "toolchain": subprocess.run(
            [sdcc, "--version"], capture_output=True, text=True,
            check=True, timeout=15,
        ).stdout.strip(),
        "module_sha256": {
            source.name: hashlib.sha256(source.read_bytes()).hexdigest()
            for source in files
        },
        "harness_source_sha256": hashlib.sha256(HARNESS.encode("ascii")).hexdigest(),
        "isolated_module_cseg_sum": sum(code_segments[name] for name in COMPONENTS),
        "mock_adapter_and_entry_cseg": code_segments["tt_link_harness"],
        "linked_mock_rom_bytes_including_startup": linked_bytes,
        "linked_mock_xram_bytes": xram_bytes,
        "linked_mock_xram_start": "0x" + xram[1].upper(),
        "linked_mock_xram_end": "0x" + xram[2].upper(),
        "linked_mock_map_dseg_bytes": int(dseg[1]),
        "linked_mock_iram_stack_start": stack[1],
        "linked_mock_iram_stack_available_bytes": int(stack[3]),
        "linked_mock_sp_start": stack[2],
        "oem_unrecorded_app_bytes": baseline["app_unrecorded_bytes"],
        "oem_largest_contiguous_unrecorded_app_bytes": baseline["stock_largest_unrecorded_span_bytes"],
        "illustrative_over_largest_contiguous_bytes":
            linked_bytes - baseline["stock_largest_unrecorded_span_bytes"],
        "illustrative_over_unrecorded_bytes":
            linked_bytes - baseline["app_unrecorded_bytes"],
        "has_actual_oem_reuse_placement": False,
        "linked_real_usb_i2c_irq_or_tt_runtime": False,
        "ram_collision_free_with_oem": False,
        "product_fits_in_oem_rom": False,
        "hardware_bringup_approved": False,
        "note": (
            "This is a conservatively instrumented standalone link including "
            "mock 16-byte EEPROM storage and C startup, not OEM overlay link. "
            "The OEM's unrecorded 1,962 bytes have no established ownership. "
            "The map DSEG and stack figures are isolated SDCC allocation "
            "metadata, not additional disjoint physical RAM allocations or "
            "proof of safe coexistence with the OEM. Actual ROM reuse, "
            "USB/I2C driver size, RAM and stack overlap must be proven "
            "before producing a device-test HEX."
        ),
    }


if __name__ == "__main__":
    result = audit_link()
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        key: result[key] for key in (
            "status", "isolated_module_cseg_sum", "mock_adapter_and_entry_cseg",
            "linked_mock_rom_bytes_including_startup",
            "linked_mock_xram_bytes", "linked_mock_map_dseg_bytes",
            "linked_mock_iram_stack_start", "linked_mock_iram_stack_available_bytes",
            "oem_unrecorded_app_bytes",
            "oem_largest_contiguous_unrecorded_app_bytes",
            "illustrative_over_largest_contiguous_bytes",
            "illustrative_over_unrecorded_bytes", "product_fits_in_oem_rom",
        )
    }, indent=2))
