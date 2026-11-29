"""Exercise the OEM reversal threshold with persistent sensor/Timer1 IRQ state."""
import shutil
import subprocess
import tempfile
import sys
import json
import unittest
from pathlib import Path

from rom_gate import STOCK, parse_hex


FIXTURE = r"""
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include "emu8051.h"

static uint8_t rom[65536];

static int irq(struct em8051 *cpu, uint16_t entry, unsigned pin, unsigned *accepted) {
    const uint16_t return_pc = 0x3000;
    cpu->mSFR[REG_P3] = pin ? 0x10 : 0;
    push_to_stack(cpu, return_pc & 255);
    push_to_stack(cpu, return_pc >> 8);
    cpu->mInterruptActive = 1;
    cpu->mPC = entry;
    *accepted = 0;
    for (unsigned ticks = 0; ticks < 500 && cpu->mPC != return_pc; ++ticks) {
        if (cpu->mPC == 0x1a13 || cpu->mPC == 0x1ab3) *accepted = 1;
        tick(cpu);
    }
    return cpu->mPC == return_pc && !cpu->mInterruptActive &&
           cpu->mSFR[REG_SP] == 0x50 && cpu->mSFR[REG_ACC] == 0x93 &&
           cpu->mSFR[REG_B] == 0xa6 && cpu->mSFR[REG_PSW] == 0x80;
}

static int run(unsigned threshold, unsigned first, unsigned gain, unsigned reverse, unsigned digital) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.mSFR[REG_SP] = 0x50;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_B] = 0xa6;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mLowerData[0x21] = 1; /* bit 08 */
    cpu.mLowerData[0x26] = !first; /* bit 30: previous direction */
    upper[0x0b] = 0x95;
    uint8_t axis = 0x95;
    unsigned previous = first;
    for (unsigned phase = 0; phase < 3; ++phase) {
        unsigned pin = first ^ (phase & 1);
        for (unsigned n = 1; n <= threshold + 260; ++n) {
            unsigned accepted;
            if (phase || n > 1) {
                /* Synthetic pin change qualifies next sensor sample through native Timer1. */
                if (!irq(&cpu, 0x35b7, !previous, &accepted) || accepted ||
                    !(cpu.mLowerData[0x21] & 1) || (cpu.mLowerData[0x25] & 8))
                    return 0;
            }
            unsigned expected = n >= threshold;
            if (expected) {
                if (digital) axis = (pin ^ reverse) ? 0x7f : 0x80;
                else axis = (uint8_t)(axis + ((pin ^ reverse) ? (int)gain : -(int)gain));
            }
            if (!irq(&cpu, 0x19a8, pin, &accepted) ||
                accepted != expected || upper[0x0b] != axis) {
                fprintf(stderr, "threshold=%u first=%u phase=%u n=%u accepted=%u expected=%u axis=%u expected_axis=%u count=%u/%u limit=%u\n",
                        threshold, first, phase, n, accepted, expected, upper[0x0b], axis,
                        cpu.mLowerData[0x6a], cpu.mLowerData[0x6d], cpu.mLowerData[0x6e]);
                return 0;
            }
            /* Without Timer1 qualification, another sensor IRQ must be ignored. */
            if (!irq(&cpu, 0x19a8, pin, &accepted) || accepted || upper[0x0b] != axis)
                return 0;
            /* Timer1 with unchanged B4 must preserve the duplicate gate. */
            if (!irq(&cpu, 0x35b7, pin, &accepted) || accepted ||
                !(cpu.mLowerData[0x21] & 1) || !(cpu.mLowerData[0x25] & 8) ||
                !irq(&cpu, 0x19a8, pin, &accepted) || accepted || upper[0x0b] != axis)
                return 0;
            previous = pin;
        }
    }
    return 1;
}

int main(int argc, char **argv) {
    if (argc != 2 && argc != 6) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fread(rom, 1, sizeof rom, file) != sizeof rom) return 2;
    fclose(file);
    if (argc == 6) {
        unsigned threshold = atoi(argv[2]), gain = atoi(argv[3]);
        unsigned reverse = atoi(argv[4]), digital = atoi(argv[5]);
        if (rom[0x19fc] != threshold || rom[0x1a9b] != threshold) return 3;
        for (unsigned first = 0; first < 2; ++first)
            if (!run(threshold, first, gain, reverse, digital)) return 4;
        printf("PASS %u emitted profile sensor samples\n", 6 * (threshold + 260));
        return 0;
    }
    if (rom[0x19fb] != 0x76 || rom[0x1a9a] != 0x76 ||
        rom[0x19fc] != 2 || rom[0x1a9b] != 2) return 3;
    const unsigned thresholds[] = {2, 1, 3, 10, 127, 254};
    unsigned cases = 0;
    for (unsigned i = 0; i < sizeof thresholds / sizeof thresholds[0]; ++i) {
        unsigned threshold = thresholds[i];
        rom[0x19fc] = rom[0x1a9b] = threshold;
        for (unsigned first = 0; first < 2; ++first) {
            if (!run(threshold, first, 1, 0, 0)) return 4;
            cases += 3 * (threshold + 260);
        }
    }
    printf("PASS %u qualified sensor samples and duplicate IRQs\n", cases);
    return 0;
}
"""


class OEMTTDirectionCPUTests(unittest.TestCase):
    def test_persistent_reversal_threshold(self):
        gcc = shutil.which("gcc")
        emulator = Path(__file__).resolve().parents[2] / "work/emu8051"
        if not gcc or not emulator.is_dir():
            self.skipTest("GCC and OEM emulator source required")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "direction.c"
            fixture.write_text(FIXTURE, encoding="ascii")
            runner = root / "direction.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(fixture),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            image = bytearray([255]) * 65536
            for address, value in parse_hex(STOCK).items():
                image[address] = value
            binary = root / "stock.bin"
            binary.write_bytes(image)
            result = subprocess.run([str(runner), str(binary)], capture_output=True, text=True, timeout=30)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertIn("qualified sensor samples", result.stdout)
            print(result.stdout.strip())
            builder = Path(__file__).resolve().parents[1] / "build_fixed_oem_profile.py"
            for threshold, gain, reverse, digital in (
                (1, 1, False, False), (2, 10, True, False),
                (3, 5, False, False), (10, 1, False, True),
                (127, 1, True, True), (254, 10, True, False),
                (1, 10, True, False), (1, 1, False, True), (1, 1, True, True),
            ):
                with self.subTest(threshold=threshold, gain=gain, reverse=reverse, digital=digital):
                    output = root / "custom_offline.hex"
                    command = [sys.executable, str(builder), "--mode", "digital" if digital else "analog",
                               "--gain", str(gain), str(output)]
                    command.extend(("--deadzone-pulses", "0") if threshold == 1 else ("--reversal-pulses", str(threshold)))
                    if reverse:
                        command.append("--reverse")
                    if digital:
                        command.extend(("--hold-ticks", "30"))
                    subprocess.run(command, check=True, capture_output=True)
                    data = parse_hex(output)
                    self.assertEqual(data.keys(), parse_hex(STOCK).keys())
                    report = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
                    self.assertEqual(report["profile"]["reversal_pulses"], threshold)
                    self.assertEqual(report["additional_recorded_bytes"], 0)
                    self.assertFalse(report["flash_ready"])
                    self.assertEqual(report["stock_tt_isr_paths_byte_identical"], threshold == 2)
                    for address, value in data.items():
                        image[address] = value
                    binary.write_bytes(image)
                    result = subprocess.run([str(runner), str(binary), str(threshold), str(gain),
                                             str(int(reverse)), str(int(digital))],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
