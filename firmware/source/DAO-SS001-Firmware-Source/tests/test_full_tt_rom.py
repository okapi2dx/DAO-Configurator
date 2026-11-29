"""Ensure the runtime/motion/EP0 cost is not hidden by the five-module link."""
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_full_tt_rom import EXTENDED_HARNESS, link_mock, measure
from rom_gate import parse_hex


CPU_HARNESS = EXTENDED_HARNESS.split("void main(void) {")[0] + r"""
__sfr __at(0xB0) test_status;
static const __code uint8_t requested[] = {0x74, 1, 2, 1, 5, 0, 244, 1};
static tt_runtime SS001_STATE other_runtime;

void main(void) {
    uint8_t i, axis, buttons;
    for (i = 0; i < sizeof(emulated_slots); ++i) emulated_slots[i] = 0xff;
    /* First save stopped after writing the version byte. */
    emulated_slots[0] = 0;
    emulated_slots[1] = 1;
    if (!tt_runtime_restore(&runtime, 127)) { test_status = 1; return; }
    setup[0] = 0x21;
    setup[1] = 9;
    setup[3] = 3;
    setup[4] = 1;
    setup[6] = 8;
    for (i = 0; i < sizeof(requested); ++i) transfer[i] = requested[i];
    other_runtime.ready = 1;
    if (tt_ep0_complete_set(setup, transfer, sizeof(transfer), 1, &other_runtime) ||
        tt_ep0_complete_set(setup, transfer, sizeof(transfer) - 1, 1, &runtime) ||
        emulated_slots[0] != 0 || emulated_slots[8] != 0xff) {
        test_status = 11;
        return;
    }
    if (!tt_ep0_complete_set(setup, transfer, sizeof(transfer), 1, &runtime)) {
        test_status = 2;
        return;
    }
    if (!tt_runtime_restore(&runtime, 127)) { test_status = 3; return; }
    setup[0] = 0xa1;
    setup[1] = 1;
    for (i = 0; i < sizeof(transfer); ++i) transfer[i] = 0;
    if (!tt_ep0_prepare_get(setup, transfer, sizeof(transfer))) { test_status = 4; return; }
    for (i = 0; i < sizeof(requested); ++i)
        if (transfer[i] != requested[i]) { test_status = 5; return; }
    if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 127 || buttons) {
        test_status = 6;
        return;
    }
    if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 127 || buttons != 0x10) {
        test_status = 7;
        return;
    }
    if (!tt_runtime_step(&runtime, 0, 4, &axis, &buttons) || axis != 127 || buttons != 0x10 ||
        !tt_runtime_step(&runtime, 0, 1, &axis, &buttons) || axis != 127 || buttons) {
        test_status = 8;
        return;
    }
    setup[0] = 0x21;
    setup[1] = 9;
    transfer[2] = 0;
    transfer[3] = 0;
    if (!tt_ep0_complete_set(setup, transfer, sizeof(transfer), 1, &runtime) ||
        !tt_runtime_restore(&runtime, 127)) { test_status = 9; return; }
    if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 127 || buttons ||
        !tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 128 || buttons) {
        test_status = 10;
        return;
    }
    /* A successful live SET keeps the current axis, but resets every
     * transient counter and installs the decoded settings. */
    runtime.gate_remaining_ms = 1001;
    runtime.fraction = 3;
    runtime.pending = -1;
    runtime.gate_direction = runtime.analog_direction = runtime.digital_direction = 1;
    runtime.analog_age = runtime.digital_age = runtime.hold_fraction = 3;
    transfer[2] = 1;
    transfer[3] = 4;
    transfer[4] = 9;
    if (!tt_ep0_complete_set(setup, transfer, sizeof(transfer), 1, &runtime) ||
        runtime.position != 128 || runtime.sensitivity != 5 || runtime.deadzone != 4 ||
        runtime.hold_ms != 9 || runtime.mode != 2 || runtime.ready != 1 ||
        runtime.gate_remaining_ms || runtime.fraction || runtime.pending ||
        runtime.gate_direction || runtime.analog_direction || runtime.digital_direction ||
        runtime.analog_age || runtime.digital_age || runtime.hold_fraction) {
        test_status = 19;
        return;
    }
    test_status = 0x51;
    for (;;) {}
}
"""

CPU_RUNNER = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "emu8051.h"

int main(int argc, char **argv) {
    static uint8_t rom[65536], xram[65536], upper[128];
    struct em8051 cpu = {0};
    FILE *file;
    unsigned tick_count;
    uint8_t status;
    if (argc != 2 || !(file = fopen(argv[1], "rb"))) return 2;
    if (fread(rom, 1, sizeof(rom), file) != sizeof(rom)) return 2;
    fclose(file);
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = sizeof(rom) - 1;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = sizeof(xram) - 1;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    for (tick_count = 0; tick_count < 100000 && cpu.mSFR[0xB0 - 0x80] == 0xff; ++tick_count)
        tick(&cpu);
    status = cpu.mSFR[0xB0 - 0x80];
    printf("8051 test status: 0x%02X after %u ticks\n", status, tick_count);
    return status == 0x51 ? 0 : 1;
}
"""


class FullRuntimeRomTests(unittest.TestCase):
    def test_idata_binary_saves_restores_and_applies_profile_on_8051(self):
        gcc = shutil.which("gcc")
        if not gcc:
            self.skipTest("gcc required for the 8051 emulator")
        emulator = Path(__file__).resolve().parents[2] / "work" / "emu8051"
        with tempfile.TemporaryDirectory(prefix="ss001-tt-cpu-") as temporary:
            folder = Path(temporary)
            image, _ = link_mock(folder, CPU_HARNESS)
            rom = bytearray([0xff] * 65536)
            for address, value in parse_hex(image).items():
                rom[address] = value
            binary = folder / "test.bin"
            binary.write_bytes(rom)
            source = folder / "runner.c"
            source.write_text(CPU_RUNNER, encoding="ascii")
            runner = folder / "runner.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(source),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True, timeout=45)
            result = subprocess.run([str(runner), str(binary)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_motion_and_ep0_are_included_in_size_audit(self):
        result = measure()
        self.assertGreater(result["component_cseg_bytes"]["tt_small_motion"], 0)
        self.assertGreater(result["component_cseg_bytes"]["tt_ep0"], 0)
        self.assertGreater(result["component_cseg_bytes"]["tt_runtime"], 0)
        self.assertEqual(result["mock_runtime_memory_space"], "data")
        self.assertEqual(result["mock_feature_buffer_memory_space"], "idata")
        self.assertLessEqual(result["linked_full_mock_rom_bytes"], 2388)
        core = result["estimated_core_without_mock_startup_or_harness_bytes"]
        self.assertEqual(core, result["linked_mock_cseg_and_const_bytes"]
                         - result["component_cseg_bytes"]["full_tt_harness"])
        self.assertEqual(result["estimated_core_margin_in_unrecorded_span_bytes"],
                         result["oem_largest_unrecorded_span_bytes"] - core)
        self.assertLess(core, result["oem_largest_unrecorded_span_bytes"])
        self.assertEqual(
            result["illustrative_over_span_bytes"],
            result["linked_full_mock_rom_bytes"] - result["oem_largest_unrecorded_span_bytes"],
        )
        self.assertEqual(
            result["illustrative_rom_without_entire_tt_motion_component_bytes"],
            result["linked_full_mock_rom_bytes"] - result["component_cseg_bytes"]["tt_small_motion"],
        )
        self.assertEqual(
            result["illustrative_over_span_even_without_tt_motion_bytes"],
            result["illustrative_rom_without_entire_tt_motion_component_bytes"]
            - result["oem_largest_unrecorded_span_bytes"],
        )
        self.assertEqual(
            result["illustrative_rom_without_motion_or_test_harness_bytes"],
            result["linked_full_mock_rom_bytes"]
            - result["component_cseg_bytes"]["tt_small_motion"]
            - result["component_cseg_bytes"]["full_tt_harness"],
        )
        self.assertEqual(
            result["illustrative_over_span_without_motion_or_test_harness_bytes"],
            result["illustrative_rom_without_motion_or_test_harness_bytes"]
            - result["oem_largest_unrecorded_span_bytes"],
        )
        self.assertFalse(result["flash_ready"])
        self.assertFalse(result["real_oem_rom_placement_verified"])
