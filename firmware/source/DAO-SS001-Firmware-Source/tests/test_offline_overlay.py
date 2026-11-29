"""Run the relocated EP0 classifier from the actual merged OEM image."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from build_offline_overlay import OVERLAY_START, audit_updater_records, build, merge_overlay, ram_layout
from oem_inplace_patch import record
from rom_gate import STOCK, parse_hex

RUNNER = r"""
#include <stdio.h>
#include <stdint.h>
#include <stdbool.h>
#include <stdlib.h>
#include <string.h>
#include "emu8051.h"

int main(int argc, char **argv) {
    static uint8_t rom[65536], xram[65536], upper[128];
    const uint8_t setup[2][8] = {{0xa1,1,0,3,1,0,8,0},{0x21,9,0,3,1,0,8,0}};
    struct em8051 cpu = {0};
    if (argc != 3) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fread(rom,1,sizeof(rom),file) != sizeof(rom)) return 2;
    fclose(file);
    cpu.mCodeMem = rom; cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram; cpu.mExtDataMaxIdx = 65535; cpu.mUpperData = upper;
    for (int mode=0; mode<2; ++mode) {
        for (int bit=-1; bit<64; ++bit) {
            reset(&cpu,false);
            memcpy(cpu.mLowerData+0x48, setup[mode], 8);
            if (bit>=0) cpu.mLowerData[0x48+bit/8] ^= 1u << (bit%8);
            cpu.mPC = strtoul(argv[2],NULL,10);
            cpu.mSFR[REG_DPL]=0x48;
            cpu.mSFR[REG_SP]=0x32;
            cpu.mLowerData[0x31]=0xfe; cpu.mLowerData[0x32]=0x7f;
            for (int i=0; i<500 && cpu.mPC!=0x7ffe; ++i) tick(&cpu);
            if (cpu.mPC!=0x7ffe || cpu.mSFR[REG_DPL]!=(bit<0 ? mode+1 : 0)) return 1;
        }
    }
    /* Exercise the actual relocated assembly over SET/GET, report kinds,
       interfaces, IDs and lengths including legacy OEM requests. */
    const uint8_t ids[] = {0, 1, 0xef, 0xf4, 0xf5, 0xf8};
    const uint8_t lengths[] = {0, 1, 7, 8, 9, 64};
    for (int mode=0; mode<2; ++mode)
    for (int kind=1; kind<=3; ++kind)
    for (int iface=0; iface<3; ++iface)
    for (int id=0; id<6; ++id)
    for (int len=0; len<6; ++len) {
        reset(&cpu,false);
        memcpy(cpu.mLowerData+0x4a,setup[mode],8);
        cpu.mLowerData[0x4c]=ids[id];
        cpu.mLowerData[0x4d]=kind;
        cpu.mLowerData[0x4e]=iface;
        cpu.mLowerData[0x50]=lengths[len];
        cpu.mPC=strtoul(argv[2],NULL,10);
        cpu.mSFR[REG_DPL]=0x4a;
        cpu.mSFR[REG_SP]=0x32;
        cpu.mLowerData[0x31]=0xfe; cpu.mLowerData[0x32]=0x7f;
        for (int i=0;i<500 && cpu.mPC!=0x7ffe;++i) tick(&cpu);
        int expected=(kind==3 && iface==1 && ids[id]==0 && lengths[len]==8) ? mode+1 : 0;
        if (cpu.mPC!=0x7ffe || cpu.mSFR[REG_DPL]!=expected) return 3;
    }
    return 0;
}
"""

class OverlayTest(unittest.TestCase):
    def test_merge_cannot_replace_immutable_stock(self):
        original = STOCK.read_bytes()
        with self.assertRaisesRegex(ValueError, "immutable OEM stock"):
            merge_overlay(STOCK, {OVERLAY_START: 0x00})
        self.assertEqual(STOCK.read_bytes(), original)

    def test_merge_rejects_incomplete_or_invalid_overlay_without_writing(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "candidate.hex"
            destination.write_text("existing", encoding="ascii")
            candidates = [
                ({}, "empty overlay"),
                ({OVERLAY_START: 0x12, OVERLAY_START + 2: 0x34}, "unrecorded holes"),
                ({OVERLAY_START: 256}, "invalid overlay"),
                ({OVERLAY_START: True}, "invalid overlay"),
                ({OVERLAY_START: 0x12, "bad": 1}, "invalid overlay"),
            ]
            for overlay, message in candidates:
                with self.subTest(message=message):
                    with self.assertRaisesRegex(ValueError, message):
                        merge_overlay(destination, overlay)
                    self.assertEqual(destination.read_text(encoding="ascii"), "existing")

    def test_updater_model_rejects_corrupt_and_duplicate_records(self):
        good = record(0, b"\x02\x37")
        expected = {0: 2, 1: 0x37}
        cases = [
            ([good[:-2] + "00", ":00000001FF"], "checksum"),
            ([good[:-4] + good[-2:], ":00000001FF"], "length"),
            ([good, good, ":00000001FF"], "overlapping"),
            ([good, ":00000101FE"], "unsupported"),
            ([good, ":00000001FF", good], "unsupported"),
        ]
        for lines, error in cases:
            with self.subTest(error=error):
                with self.assertRaisesRegex(ValueError, error):
                    audit_updater_records(lines, expected)

    def test_oem_setup_overlap_is_reported(self):
        layout = ram_layout("ISEG 00000045 0000002A = 42. bytes (REL,CON)")
        self.assertEqual(layout["setup_overlap"], list(range(0x4A, 0x52)))
        self.assertEqual(layout["tt_overlap"], [0x6A, 0x6D, 0x6E])
        self.assertEqual(ram_layout("ISEG 00000060 00000005 = 5. bytes")["setup_overlap"], [])
        self.assertEqual(ram_layout("ISEG 00000080 0000002A = 42. bytes")["tt_overlap"],
                         [0x85, 0x86, 0x8B, 0x92, 0x93, 0xA8])

    def test_rejects_extended_address_record_that_could_overwrite_reset(self):
        lines = [":020000000237C5", ":020000040000FA", ":00000001FF"]
        with self.assertRaisesRegex(ValueError, "unsupported OEM updater record"):
            audit_updater_records(lines, {0: 2, 1: 0x37})

    def test_relocated_feature_dispatch(self):
        emulator = Path(__file__).resolve().parents[2] / "work" / "emu8051"
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            hexfile = folder / "merged.hex"
            address = build(hexfile)
            lines = hexfile.read_text(encoding="ascii").splitlines()
            self.assertTrue(all(bytes.fromhex(line[1:])[3] == 0 for line in lines[:-1]))
            self.assertEqual(lines[-1], ":00000001FF")
            rom = bytearray([255]) * 65536
            for offset, value in parse_hex(hexfile).items():
                rom[offset] = value
            binary = folder / "merged.bin"
            binary.write_bytes(rom)
            source = folder / "runner.c"
            source.write_text(RUNNER, encoding="ascii")
            runner = folder / "runner.exe"
            subprocess.run([shutil.which("gcc") or "gcc", "-O2", "-I"+str(emulator),
                            str(source), *(str(emulator / name) for name in
                            ("core.c","opcodes.c","disasm.c")), "-o", str(runner)], check=True)
            subprocess.run([str(runner), str(binary), str(address)], check=True, timeout=10)
