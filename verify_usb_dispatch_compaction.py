"""Differentially exercise the relocated USB selection routines on emu8051."""
import argparse
from pathlib import Path
import subprocess
import tempfile

from build_rom_usb_journal_9668 import build_rom_usb_journal_9668
from build_rom_usb_compact_9668 import build_rom_usb_compact_9668


CHECKS = r'''
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "emu8051.h"

static uint8_t baseline[65536], compact[65536];
static unsigned faults;
static void fault(struct em8051 *cpu, int error) {
    fprintf(stderr, "Emulator exception %d at %04x\n", error, cpu->mPC);
    faults++;
}

static int run(struct em8051 *cpu, uint8_t *rom, uint8_t *upper,
               unsigned entry, unsigned kind, unsigned index,
               unsigned interface, unsigned selector, unsigned flags,
               unsigned mode, unsigned requested, unsigned endpoint) {
    memset(cpu, 0, sizeof(*cpu));
    memset(upper, 0, 128);
    cpu->mCodeMem = rom;
    cpu->mCodeMemMaxIdx = 65535;
    cpu->mUpperData = upper;
    reset(cpu, false);
    cpu->except = fault;
    memset(cpu->mLowerData, 0xa5, 128);
    cpu->mLowerData[0x26] = flags;
    cpu->mLowerData[0x4c] = index;
    cpu->mLowerData[0x4d] = kind;
    cpu->mLowerData[0x4e] = interface;
    cpu->mLowerData[0x50] = requested;
    cpu->mLowerData[0x54] = selector;
    cpu->mLowerData[0x59] = endpoint;
    upper[6] = mode;
    cpu->mSFR[REG_ACC] = kind;
    cpu->mSFR[REG_PSW] = 0x80;
    cpu->mSFR[REG_SP] = 0xac;
    cpu->mPC = entry;
    for (unsigned step = 0; step < 1000 && !faults; ++step) {
        if (cpu->mPC == 0x199b || cpu->mPC == 0x199e || cpu->mPC == 0x1dc3)
            return 1;
        tick(cpu);
    }
    return 0;
}

static unsigned cases;
static int compare(unsigned entry, unsigned kind, unsigned index,
                   unsigned interface, unsigned selector, unsigned flags,
                   unsigned mode, unsigned requested, unsigned endpoint) {
    struct em8051 before, after;
    uint8_t a[128], b[128];
    ++cases;
    if (!run(&before, baseline, a, entry, kind, index, interface, selector,
             flags, mode, requested, endpoint) ||
        !run(&after, compact, b, entry, kind, index, interface, selector,
             flags, mode, requested, endpoint) ||
        before.mPC != after.mPC ||
        memcmp(before.mLowerData, after.mLowerData, 128) ||
        memcmp(before.mSFR, after.mSFR, 128) || memcmp(a, b, 128)) {
        fprintf(stderr, "Mismatch entry=%04x kind=%02x index=%02x interface=%02x selector=%02x flags=%02x mode=%02x length=%02x endpoint=%02x exits=%04x/%04x\n",
                entry, kind, index, interface, selector, flags, mode,
                requested, endpoint, before.mPC, after.mPC);
        return 0;
    }
    return 1;
}

static int read_image(const char *path, uint8_t *image) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    int ok = fread(image, 1, 65536, f) == 65536;
    fclose(f);
    return ok;
}

int main(int argc, char **argv) {
    if (argc != 3 || !read_image(argv[1], baseline) || !read_image(argv[2], compact)) return 2;
    const unsigned sizes[] = {0, 8, 64, 255};
    for (unsigned flags = 0; flags < 16; flags += 4)
    for (unsigned mode = 0; mode < 4; ++mode) {
        for (unsigned kind = 0; kind < 256; ++kind)
            if (!compare(0x1780, kind, 0, 0, 0, flags, mode, 64, 0)) return 1;
        for (unsigned index = 0; index < 256; ++index) {
            if (!compare(0x1780, 3, index, 0, 0, flags, mode, 64, 0) ||
                !compare(0x1780, 0x21, 0, index, 0, flags, mode, 64, 0) ||
                !compare(0x1780, 0x22, 0, index, 0, flags, mode, 64, 0)) return 1;
        }
        for (unsigned i = 0; i < 4; ++i)
        for (unsigned endpoint = 0; endpoint < 2; ++endpoint)
            if (!compare(0x1780, 1, 0, 0, 0, flags, mode, sizes[i], endpoint)) return 1;
    }
    for (unsigned kind = 0; kind < 256; ++kind)
    for (unsigned index = 0; index < 256; ++index)
        if (!compare(0x1cc6, kind, index, 0, 0, 0, 0, 64, 0)) return 1;
    for (unsigned selector = 0; selector < 256; ++selector)
        if (!compare(0x1cc6, 3, 0xef, 0, selector, 0, 0, 64, 0)) return 1;
    printf("PASS %u differential USB dispatch cases; identical exit, RAM and SFR state\n", cases);
    return 0;
}
'''


def verify(work, *, dense=False, extra_dense=False):
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, before, after, exe = (root / name for name in
                                       ('dispatch.c', 'baseline.bin', 'compact.bin', 'dispatch.exe'))
        fixture.write_text(CHECKS, encoding='ascii')
        before.write_bytes(build_rom_usb_journal_9668(work))
        after.write_bytes(build_rom_usb_compact_9668(work, dense=dense, extra_dense=extra_dense))
        emulator = work / 'emu8051'
        subprocess.run(['gcc', '-O2', '-I' + str(emulator), str(fixture),
                        *(str(emulator / name) for name in ('core.c', 'opcodes.c', 'disasm.c')),
                        '-o', str(exe)], check=True)
        subprocess.run([str(exe), str(before), str(after)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('--dense', action='store_true')
    parser.add_argument('--extra-dense', action='store_true')
    args = parser.parse_args()
    verify(args.legacy_work.resolve(), dense=args.dense, extra_dense=args.extra_dense)
