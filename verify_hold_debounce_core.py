"""Verify the 8051 hold and debounce routines instruction by instruction."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_hold_debounce_core import build_timing_core
from build_hold_debounce_integration import build_timing_integration


CPU_FIXTURE = r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "emu8051.h"

static uint8_t rom[65536], memory[65536], upper[128];
static unsigned faults;

static void fault(struct em8051 *cpu, int code) {
    fprintf(stderr, "8051 exception %d at %04x\n", code, cpu->mPC);
    ++faults;
}

static void init(struct em8051 *cpu) {
    memset(cpu, 0, sizeof(*cpu));
    memset(memory, 0, sizeof(memory));
    cpu->mCodeMem = rom;
    cpu->mCodeMemMaxIdx = 65535;
    cpu->mExtData = memory;
    cpu->mExtDataMaxIdx = 65535;
    cpu->mUpperData = upper;
    reset(cpu, false);
    cpu->except = fault;
    cpu->mSFR[REG_SP] = 0xac;
}

static int run(struct em8051 *cpu, unsigned entry, unsigned argument) {
    cpu->mSFR[REG_ACC] = (uint8_t)argument;
    push_to_stack(cpu, 0x00);
    push_to_stack(cpu, 0x20);
    cpu->mPC = entry;
    cpu->mTickDelay = 0;
    for (unsigned step = 0; step < 500 && cpu->mPC != 0x2000 && !faults; ++step)
        tick(cpu);
    if (faults || cpu->mPC != 0x2000 || cpu->mSFR[REG_SP] != 0xac)
        return -1;
    return cpu->mSFR[REG_ACC];
}

"""

MATRIX = r"""
static int test_hold(struct em8051 *cpu) {
    for (unsigned duration = 0; duration <= 255; ++duration) {
        for (unsigned direction = 0x10; direction <= 0x20; direction += 0x10) {
            init(cpu);
            memory[0x8050] = (uint8_t)duration;
            if (run(cpu, 0x4000, direction) < 0) return 0;
            unsigned reports = duration ? duration : 1;
            for (unsigned tick = 0; tick < reports; ++tick)
                if (run(cpu, 0x4020, 0) != (int)direction) return 0;
            if (run(cpu, 0x4020, 0) != 0) return 0;
            if (run(cpu, 0x4000, direction) < 0 ||
                run(cpu, 0x4000, 0x30 ^ direction) < 0 ||
                run(cpu, 0x4020, 0) != (int)(0x30 ^ direction)) return 0;
        }
    }
    return 1;
}

static int test_debounce(struct em8051 *cpu) {
    for (unsigned button = 0; button < 7; ++button) {
        unsigned mask = 1u << button;
        for (unsigned limit = 0; limit <= 255; ++limit) {
            init(cpu);
            memory[0x8061 + button] = (uint8_t)limit;
            unsigned samples = limit ? limit : 1;
            for (unsigned i = 1; i <= samples; ++i)
                if (run(cpu, 0x4040, mask | 0x80) != (int)(0x80 | (i == samples ? mask : 0)))
                    return 0;
            for (unsigned i = 1; i <= samples; ++i)
                if (run(cpu, 0x4040, 0) != (int)(i == samples ? 0 : mask))
                    return 0;
        }
    }
    init(cpu);
    for (unsigned i = 0; i < 7; ++i) memory[0x8061+i] = (uint8_t)i;
    uint8_t accepted = 0, count[7] = {0};
    uint32_t random = 123456789;
    for (unsigned i = 0; i < 32768; ++i) {
        random = random * 1664525u + 1013904223u;
        uint8_t raw = (uint8_t)(random >> 24);
        for (unsigned key = 0; key < 7; ++key) {
            uint8_t mask = (uint8_t)(1u << key);
            if (((raw ^ accepted) & mask) == 0) count[key] = 0;
            else if (++count[key] >= memory[0x8061 + key]) {
                accepted ^= mask;
                count[key] = 0;
            }
        }
        if (run(cpu, 0x4040, raw) != (accepted | (raw & 0x80))) return 0;
    }
    return 1;
}


"""


INTEGRATION = r"""
static uint8_t report[5];
static unsigned bytes_sent;

static void capture(struct em8051 *cpu, uint16_t address, uint8_t value) {
    (void)cpu;
    if (address == 0xffdc) {
        if (bytes_sent < sizeof(report)) report[bytes_sent++] = value;
        else ++faults;
    }
    memory[address] = value;
}

static int scan_buttons(struct em8051 *cpu, uint8_t raw) {
    upper[0x92-0x80] = raw;
    cpu->mPC = 0x2425;
    cpu->mTickDelay = 0;
    for (unsigned step = 0; step < 500 && cpu->mPC != 0x323f && !faults; ++step)
        tick(cpu);
    if (cpu->mPC != 0x323f || faults || cpu->mSFR[REG_SP] != 0xae ||
        upper[0x92-0x80] != raw) return 0;
    // The existing USB service owns this frame from here.
    cpu->mSFR[REG_SP] = 0xac;
    return 1;
}

static int emit(struct em8051 *cpu, uint8_t expected_axis, uint8_t expected_low, uint8_t expected_high) {
    bytes_sent = 0;
    cpu->xwrite = capture;
    return run(cpu, 0x360e, 0) >= 0 && bytes_sent == 5 &&
        report[0] == expected_axis && report[1] == 0 && report[2] == expected_low &&
        report[3] == expected_high && report[4] == 0;
}

static int test(struct em8051 *cpu) {
    init(cpu);
    upper[0x8b-0x80] = 23;
    upper[0x93-0x80] = 0xc3;
    memory[0x8061] = 2;
    memory[0x8067] = 3;
    // Sample independently of report availability.
    if (!scan_buttons(cpu, 0xc1) || !scan_buttons(cpu, 0xc1) ||
        !emit(cpu, 23, 0x81, 0xc3) || !scan_buttons(cpu, 0xc1) ||
        !emit(cpu, 23, 0xc1, 0xc3)) return 0;
    if (!scan_buttons(cpu, 0) || !emit(cpu, 23, 0x41, 0xc3) ||
        !scan_buttons(cpu, 0) || !emit(cpu, 23, 0x40, 0xc3) ||
        !scan_buttons(cpu, 0) || !emit(cpu, 23, 0, 0xc3)) return 0;
    memory[0x8036] = 1;
    for (unsigned duration = 0; duration <= 255; ++duration) {
        memory[0x8050] = duration;
        cpu->mLowerData[7] = 1;
        if (run(cpu, 0x3a40, 0) < 0) return 0;
        unsigned scans = duration ? duration : 1;
        for (unsigned tick = 0; tick < scans; ++tick)
            if (run(cpu, 0x3be8, 0) < 0 || !emit(cpu, 127, 0, 0xd3))
                return 0;
        if (run(cpu, 0x3be8, 0) < 0 || !emit(cpu, 127, 0, 0xc3)) return 0;
    }
    puts("PASS: REV9662 scan hook -> filtered B1-B7 -> original USB packet, and digital hold through timer hook");
    return 1;
}
"""

MAIN = r"""
int main(int argc, char **argv) {
    if (argc != 2) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fread(rom, 1, sizeof(rom), file) != sizeof(rom)) return 2;
    fclose(file);
    struct em8051 cpu;
    return test(&cpu) ? 0 : 1;
}
"""

MATRIX += r"""
static int test(struct em8051 *cpu) {
    if (!test_hold(cpu)) { fprintf(stderr, "hold matrix failed\n"); return 0; }
    if (!test_debounce(cpu)) { fprintf(stderr, "debounce matrix failed\n"); return 0; }
    puts("PASS: all 256 hold values, two directions and retrigger");
    puts("PASS: all 256 debounce values for each B1-B7 press/release, B8 passthrough, 32768 mixed scans");
    return 1;
}
"""


def run_fixture(work: Path, temporary: Path, checks: str, image: bytes) -> None:
    fixture, binary, exe = (temporary / name for name in ('verify.c', 'core.bin', 'verify.exe'))
    fixture.write_text(CPU_FIXTURE + checks + MAIN)
    binary.write_bytes(image)
    subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture), 'work/emu8051/core.c',
                    'work/emu8051/opcodes.c', 'work/emu8051/disasm.c', '-o', str(exe)],
                   cwd=work.parent, check=True)
    subprocess.run([str(exe), str(binary)], check=True)


def verify(work: Path) -> None:
    code = build_timing_core()
    core_image = bytearray(65536)
    for address, instructions in code.items():
        core_image[address:address + len(instructions)] = instructions
    with tempfile.TemporaryDirectory() as temporary:
        run_fixture(work, Path(temporary), MATRIX, bytes(core_image))
        run_fixture(work, Path(temporary), INTEGRATION,
                    build_timing_integration(work))
    print(f'8051 core instructions: {sum(map(len, code.values()))} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

