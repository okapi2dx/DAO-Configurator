"""Execute the OEM TT timer release path, independently of physical timing."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from rom_gate import STOCK, parse_hex


FIXTURE = r"""
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "emu8051.h"

static uint8_t rom[65536];

static int timer_irq(struct em8051 *cpu) {
    const uint16_t return_pc = 0x3000;
    push_to_stack(cpu, return_pc & 0xff);
    push_to_stack(cpu, return_pc >> 8);
    cpu->mInterruptActive = 1;
    cpu->mPC = 0x2c82;
    for (unsigned ticks = 0; ticks < 500 && cpu->mPC != return_pc; ++ticks)
        tick(cpu);
    return cpu->mPC == return_pc && !cpu->mInterruptActive &&
           cpu->mSFR[REG_SP] == 0x50 && cpu->mSFR[REG_ACC] == 0x93 &&
           cpu->mSFR[REG_PSW] == 0x80;
}

static int run(unsigned threshold, unsigned branch, unsigned mode, unsigned pin, unsigned fixed_digital) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = sizeof rom - 1;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = sizeof xram - 1;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.mSFR[REG_SP] = 0x50;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mLowerData[0x23] = pin ? 2 : 0; /* bit 0x19, previous pin */
    cpu.mLowerData[0x25] = 0x1c; /* bits 0x2A, 0x2B and 0x2C */
    cpu.mLowerData[0x6a] = 3;
    cpu.mLowerData[0x6d] = 4;
    cpu.mLowerData[0x6f] = 0x20;
    upper[0x86 - 0x80] = mode;
    upper[0x8b - 0x80] = 0x80;
    for (unsigned count = 0; count < threshold; ++count) {
        if (!timer_irq(&cpu) || cpu.mLowerData[0x42] != count + 1 ||
            cpu.mLowerData[0x6f] != 0x20 || upper[0x8b - 0x80] != 0x80)
            return 0;
    }
    if (!timer_irq(&cpu) || cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d] ||
        cpu.mLowerData[0x42] != threshold || upper[0x86 - 0x80] != mode)
        return 0;
    return cpu.mLowerData[0x6f] == (branch ? 0 : 0x20) &&
           upper[0x8b - 0x80] == ((branch && (fixed_digital || mode == 1)) ? 0 : 0x80);
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fread(rom, 1, sizeof rom, file) != sizeof rom) return 2;
    fclose(file);
    if (rom[0x2cb0] != 0x94 ||
        rom[0x2c95] != 0x94 || rom[0x2c96] != 31) return 3;
    unsigned fixed_digital = rom[0x2ce8] == 0x74 && rom[0x2ce9] == 1 && rom[0x2cea] == 0;
    unsigned original_threshold = rom[0x2cb1];
    for (unsigned mode = 0; mode < 4; ++mode)
        for (unsigned pin = 0; pin < 2; ++pin)
            if (!run(original_threshold, 1, mode, pin, fixed_digital) ||
                !run(31, 0, mode, pin, fixed_digital)) return 6;
    const unsigned thresholds[] = {0, 1, 10, 30, 255};
    unsigned cases = 0;
    for (unsigned i = 0; i < sizeof thresholds / sizeof thresholds[0]; ++i) {
        rom[0x2cb1] = thresholds[i];
        for (unsigned mode = 0; mode < 4; ++mode)
            for (unsigned pin = 0; pin < 2; ++pin) {
                if (!run(thresholds[i], 1, mode, pin, fixed_digital)) {
                    fprintf(stderr, "release mismatch threshold=%u mode=%u pin=%u\n", thresholds[i], mode, pin);
                    return 4;
                }
                if (!run(31, 0, mode, pin, fixed_digital)) {
                    fprintf(stderr, "alternate branch mismatch mode=%u pin=%u\n", mode, pin);
                    return 5;
                }
                cases += 2;
            }
    }
    printf("PASS %u OEM timer branch cases\n", cases);
    return 0;
}
"""


class OEMTTTimerCPUTests(unittest.TestCase):
    def test_release_threshold_and_alternate_path(self):
        gcc = shutil.which("gcc")
        emulator = Path(__file__).resolve().parents[2] / "work/emu8051"
        if not gcc or not emulator.is_dir():
            self.skipTest("GCC and OEM emulator source required")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "timer.c"
            fixture.write_text(FIXTURE, encoding="ascii")
            runner = root / "timer.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(fixture),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            published = Path.home() / "OneDrive/Documents/ChatGPT/DAO 2/build"
            profiles = [STOCK, *(published / f"SS001_FIXED_DIGITAL_{direction}_1X_OFFLINE.hex"
                                  for direction in ("NORMAL", "REVERSE"))]
            builder = published.parent / "build_oem_tt_profile.py"
            import sys
            for reverse in (False, True):
                for ticks in (0, 1, 10, 30, 255):
                    custom = root / f"digital-{reverse}-{ticks}.hex"
                    subprocess.run([sys.executable, str(builder), "--mode", "digital",
                                    *( ["--reverse"] if reverse else []), "--hold-ticks", str(ticks),
                                    "--output", str(custom)], check=True, capture_output=True)
                    self.assertEqual(parse_hex(custom)[0x2cb1], ticks)
                    profiles.append(custom)
            for profile in profiles:
                with self.subTest(profile=profile.name):
                    image = bytearray([255]) * 65536
                    for address, value in parse_hex(profile).items():
                        image[address] = value
                    if profile != STOCK:
                        self.assertEqual(image[0x2ce8:0x2ceb], bytes.fromhex("74 01 00"))
                    binary = root / "profile.bin"
                    binary.write_bytes(image)
                    result = subprocess.run([str(runner), str(binary)], capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertIn("PASS 80 OEM timer branch cases", result.stdout)
