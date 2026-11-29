import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_oem_boot_i2c_reuse import audit
from build_fixed_oem_profile import build
from rom_gate import STOCK, parse_hex
from test_oem_tt_angular_cpu import instrument_ram_access


CONTINUATION = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "emu8051.h"

static uint8_t context[65923], code[65536], xram[65536], upper[128];
static unsigned faults, guard, accesses;
static struct em8051 deepest;
static uint8_t deepest_upper[128], deepest_xram[65536];
static unsigned main_peak, irq_peak;

static int stack_probe(unsigned branch, unsigned count, unsigned delayed, unsigned pin) {
    struct em8051 cpu = deepest;
    uint8_t saved_upper[128], saved_xram[65536];
    memcpy(saved_upper, deepest_upper, sizeof saved_upper);
    memcpy(saved_xram, deepest_xram, sizeof saved_xram);
    cpu.mUpperData = saved_upper;
    cpu.mExtData = saved_xram;
    const unsigned sp = cpu.mSFR[REG_SP], pc = cpu.mPC;
    const uint8_t acc = cpu.mSFR[REG_ACC], psw = cpu.mSFR[REG_PSW],
        b = cpu.mSFR[REG_B], dpl = cpu.mSFR[REG_DPL], dph = cpu.mSFR[REG_DPH];
    cpu.mSFR[REG_IE] = 0x86;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TCON] = 0x24; /* Synthetic Timer0 expiry, timer stopped. */
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mLowerData[0x42] = count;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mSFR[REG_P3] = (cpu.mSFR[REG_P3] & 0xef) | (pin ? 0x10 : 0);
    cpu.mTickDelay = 1;
    unsigned timer_seen = 0, injected = 0, high_seen = 0, nested = 0;
    for (unsigned i = 0; i < 2000; ++i) {
        if ((cpu.mInterruptActive & 1) && !injected &&
            cpu.mPC == (delayed ? 0x2c86 : 0x2c82) && cpu.mTickDelay <= 1) {
            if (delayed && (cpu.mSFR[REG_IE] & 0x80)) break;
            cpu.mSFR[REG_TCON] |= 8;
            injected = 1;
        }
        if (timer_seen && injected && high_seen && !cpu.mInterruptActive &&
            cpu.mPC == pc) {
            if (cpu.mSFR[REG_SP] != sp || cpu.mSFR[REG_ACC] != acc ||
                cpu.mSFR[REG_PSW] != psw || cpu.mSFR[REG_B] != b ||
                cpu.mSFR[REG_DPL] != dpl || cpu.mSFR[REG_DPH] != dph ||
                cpu.mSFR[REG_IE] != 0x86 || (!delayed && !nested) ||
                memcmp(saved_upper, deepest_upper, sp - 0x80 + 1) || faults) break;
            return 1;
        }
        unsigned masked = !(cpu.mSFR[REG_IE] & 0x80);
        tick(&cpu);
        if (cpu.mSFR[REG_SP] < sp || (masked && !high_seen && (cpu.mInterruptActive & 2)) ||
            (masked && injected && !high_seen && !(cpu.mSFR[REG_TCON] & 8))) break;
        if (cpu.mSFR[REG_SP] > irq_peak) irq_peak = cpu.mSFR[REG_SP];
        if (cpu.mInterruptActive & 1) timer_seen = 1;
        if (cpu.mInterruptActive & 2) {
            high_seen = 1;
            if (cpu.mInterruptActive & 1) nested = 1;
            cpu.mSFR[REG_TCON] &= 0xf7; /* Generic core does not ack IE1. */
        }
    }
    fprintf(stderr, "stack probe branch=%u count=%u delayed=%u pin=%u pc=%04x/%04x SP=%02x/%02x timer=%u inject=%u high=%u nested=%u faults=%u\n",
            branch, count, delayed, pin, cpu.mPC, pc, cpu.mSFR[REG_SP], sp, timer_seen, injected, high_seen, nested, faults);
    return 0;
}

void observe_tt_ram(struct em8051 *cpu, uint8_t address, unsigned write) {
    if (guard && (address == 0x6a || address == 0x6d)) {
        fprintf(stderr, "main RAM %s pc=%04x address=%02x\n",
                write ? "write" : "read", cpu->mPC, address);
        ++accesses;
    }
}

static void fault(struct em8051 *cpu, int reason) {
    fprintf(stderr, "CPU exception %d at %04x\n", reason, cpu->mPC);
    ++faults;
}

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *f = fopen(argv[1], "rb");
    if (!f || fread(context, 1, sizeof context, f) != sizeof context) return 2;
    fclose(f);
    struct em8051 cpu = {0};
    cpu.mCodeMem = code;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 65535;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    memcpy(cpu.mLowerData, context, 128);
    memcpy(upper, context + 128, 128);
    memcpy(cpu.mSFR, context + 256, 128);
    memcpy(xram, context + 384, 65536);
    memset(code, 255, sizeof code);
    memcpy(code, xram, 16384); /* Model AF remap explicitly. */
    cpu.mPC = context[65920] | (context[65921] << 8);
    cpu.mTickDelay = context[65922];
    cpu.except = fault;
    unsigned events = 0, wait_release = 0, normal = 0, alternate = 0;
    for (unsigned tick_count = 0; tick_count < 2000000 && !faults && !accesses; ++tick_count) {
        if (cpu.mTickDelay <= 1) {
            if (cpu.mPC == 0x239a && !wait_release) {
                cpu.mLowerData[0x27] |= 4; /* Synthetic USB-ready flag. */
                wait_release = 1;
            }
            if (cpu.mPC == 0x23a7) {
                if (!events) {
                    /* Nonzero live signed-pulse state must survive the main loop. */
                    cpu.mLowerData[0x6a] = 5;
                    cpu.mLowerData[0x6d] = 255;
                }
                guard = 1;
                /* Exercise both stock scheduler arms after boot. */
                if (events < 32) cpu.mLowerData[0x28] &= 0xef;
                else cpu.mLowerData[0x28] |= 0x10;
                cpu.mSFR[0xc8 - 0x80] |= 0x80; /* Synthetic scheduler tick. */
                ++events;
                if (events == 65) break;
            }
            if (guard && !cpu.mInterruptActive && cpu.mSFR[REG_SP] > main_peak) {
                main_peak = cpu.mSFR[REG_SP];
                deepest = cpu;
                memcpy(deepest_upper, upper, sizeof upper);
                memcpy(deepest_xram, xram, sizeof xram);
            }
            if (cpu.mPC == 0x2404) ++normal;
            if (cpu.mPC == 0x23ed) ++alternate;
        }
        tick(&cpu);
    }
    if (faults || accesses || events != 65 || normal != 32 || alternate != 8 ||
        cpu.mLowerData[0x6a] != 5 || cpu.mLowerData[0x6d] != 255) {
        fprintf(stderr, "main pc=%04x events=%u normal=%u alternate=%u faults=%u accesses=%u\n",
                cpu.mPC, events, normal, alternate, faults, accesses);
        return 3;
    }
    guard = 0;
    if (main_peak < 0xac || main_peak >= 0xf0) return 4;
    unsigned probes = 0;
    for (unsigned branch = 0; branch < 2; ++branch) {
        for (unsigned pin = 0; pin < 2; ++pin) {
            if (!stack_probe(branch, branch ? 255 : 31, 0, pin)) return 4;
            ++probes;
            if (code[0x2c83] == 0xa8) {
                if (!stack_probe(branch, branch ? 255 : 31, 1, pin)) return 4;
                ++probes;
            }
            if (code[0x2c83] == 0xa8 && (code[0x2c8d] == 0x80 || code[0x2c8d] == 0x30) && branch) {
                /* Test the fixed release and the independent idle threshold. */
                const unsigned hold = code[0x2cb3];
                const unsigned counts[] = {hold, hold < 255 ? hold + 1 : hold - 1, 31};
                for (unsigned n = 0; n < sizeof counts / sizeof counts[0]; ++n) {
                    unsigned count = counts[n];
                    for (unsigned delayed = 0; delayed < 2; ++delayed) {
                        if (!stack_probe(branch, count, delayed, pin)) return 4;
                        ++probes;
                    }
                }
            }
        }
    }
    printf("PASS 64 main scheduler cycles after modeled AF handoff; main SP=%02x IRQ SP=%02x; %u stack probes\n",
           main_peak, irq_peak, probes);
    return 0;
}
"""


class OemBootI2cReuseTest(unittest.TestCase):
    def test_legacy_emulation_authenticates_but_does_not_approve_hardware(self):
        result = audit()
        self.assertEqual(result["historical_cpu_cases"], 24)
        self.assertEqual(result["historical_candidate_continuations"], 6)
        self.assertGreater(result["authenticated_files"], 0)
        self.assertTrue(result["oem_i2c_offline_model_verified"])
        self.assertFalse(result["physical_eeprom_mapping_qualified"])
        self.assertFalse(result["hardware_bringup_approved"])


    def test_fixed_profiles_follow_oem_gpio_serial_boot(self):
        gcc = shutil.which("gcc")
        work = Path(__file__).resolve().parents[2] / "work"
        if not gcc or not (work / "qa-stock-boot-i2c/probe.c").is_file():
            self.skipTest("GCC and authenticated OEM GPIO model required")
        audit()
        emulator = work / "emu8051"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            runner = root / "boot.exe"
            subprocess.run([gcc, "-O2", "-I" + str(work), "-I" + str(emulator),
                            str(work / "qa-stock-boot-i2c/probe.c"),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            continuation = root / "continuation.c"
            continuation.write_text(CONTINUATION, encoding="ascii")
            opcodes = root / "opcodes.c"
            opcodes.write_text(instrument_ram_access(
                (emulator / "opcodes.c").read_text(encoding="utf-8")), encoding="utf-8")
            continuation_runner = root / "continuation.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(continuation),
                            str(opcodes), *(str(emulator / name) for name in ("core.c", "disasm.c")),
                            "-o", str(continuation_runner)], check=True, capture_output=True)
            profiles = [STOCK]
            for name, options in (
                ("native", dict(mode="analog", gain=10, reverse=True, deadzone_pulses=0)),
                ("angular", dict(mode="analog", gain=5, deadzone_pulses=12)),
                ("digital", dict(mode="digital", reverse=True, deadzone_pulses=12, hold_ticks=2)),
                ("digital_zero_hold", dict(mode="digital", deadzone_pulses=12, hold_ticks=0)),
                ("digital_long_hold", dict(mode="digital", deadzone_pulses=12, hold_ticks=255)),
                ("digital_default_hold", dict(mode="digital", deadzone_pulses=12)),
            ):
                output = root / (name + "_offline.hex")
                build(output, **options)
                profiles.append(output)

            cases = ((0, 97, 0), (165, 255, 1), (255, 255, 0), (255, 97, 1))
            baseline = {}
            continuations = 0
            stock_code = root / "stock.bin"
            stock_data = parse_hex(STOCK)
            stock_code.write_bytes(bytes(stock_data.get(i, 255) for i in range(65536)))
            for profile in profiles:
                data = parse_hex(profile)
                image = bytes(data.get(address, 255) for address in range(65536))
                code = root / "code.bin"
                eeprom = root / "serial.bin"
                code.write_bytes(image)
                eeprom.write_bytes(image[:16384])
                for seed, tag, write_allowed in cases:
                    with self.subTest(profile=profile.name, seed=seed, tag=tag, write=write_allowed):
                        reference = None
                        for executable_code in ((stock_code,) if profile == STOCK else (stock_code, code)):
                            context = root / "context.bin"
                            updated = root / "updated.bin"
                            context.unlink(missing_ok=True)
                            updated.unlink(missing_ok=True)
                            args = [str(runner), str(executable_code), str(eeprom), str(seed), "0", str(tag),
                                    str(write_allowed), str(context), str(updated)]
                            result = subprocess.run(args, capture_output=True, text=True, timeout=60)
                            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                            row = json.loads(result.stdout)
                            self.assertEqual(row["bus_faults"], 0)
                            self.assertEqual(row["resume_pc"], 0x1C78 if tag == 97 or write_allowed else 0x1CA3)
                            state = None
                            if tag == 97 or write_allowed:
                                state = context.read_bytes()
                                self.assertEqual(len(state), 65923)
                                self.assertEqual(state[384:384 + 0x3F40], image[:0x3F40])
                                expected_eeprom = bytearray(image[:16384])
                                expected_eeprom[0x3FFE] = 97
                                self.assertEqual(updated.read_bytes(), expected_eeprom)
                                if executable_code == code or profile == STOCK:
                                    continued = subprocess.run([str(continuation_runner), str(context)],
                                                               capture_output=True, text=True, timeout=30)
                                    self.assertEqual(continued.returncode, 0,
                                                     continued.stdout + continued.stderr)
                                    print(profile.name, seed, tag, write_allowed, continued.stdout.strip())
                                    continuations += 1
                            else:
                                self.assertFalse(context.exists())
                                self.assertFalse(updated.exists())
                            key = (seed, tag, write_allowed)
                            if profile == STOCK:
                                baseline[key] = row
                            else:
                                self.assertEqual(row, baseline[key])
                                if executable_code == stock_code:
                                    reference = (row, state)
                                else:
                                    # The serial contents affect simulated Timer0 elapsed counts.
                                    # Compare complete CPU state using identical serial contents.
                                    self.assertEqual(row, reference[0])
                                    if state is not None:
                                        differences = [(hex(i), a, b) for i, (a, b) in
                                                       enumerate(zip(state, reference[1])) if a != b]
                                        self.assertFalse(differences, differences[:30])
            print("PASS 52 GPIO I2C boot executions; 24 candidate/stock same-data comparisons")
            self.assertEqual(continuations, 21)
            print(f"PASS {continuations * 64} main scheduler cycles after modeled AF handoff")
