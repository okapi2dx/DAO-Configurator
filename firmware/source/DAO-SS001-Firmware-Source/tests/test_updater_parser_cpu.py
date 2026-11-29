"""Run the OEM updater's record-to-buffer instruction slice offline."""
import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "work"), str(ROOT / "work" / "qa-updater-x86")]
from audit_updater_hex_envelope import EXE, EXPECTED_SHA256
from audit_paged_memory import link_paged_overlay
from build_offline_overlay import build, merge_overlay
from build_fixed_oem_profile import build as build_fixed
from oem_tt_descriptor import patch_descriptor, verify_descriptor_transfer
from rom_gate import STOCK, parse_hex
import pefile
from unicorn import Uc, UC_ARCH_X86, UC_MODE_32
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESI, UC_X86_REG_EDI
from verify_updater_x86_loop import LoopMachine

CODE = 0x404000
FRAME = 0x200100
STRING = 0x210100
IMAGE = 0x220000


def execute_records(segments, initial):
    blob = EXE.read_bytes()
    if hashlib.sha256(blob).hexdigest() != EXPECTED_SHA256:
        raise ValueError("unexpected updater version")
    pe = pefile.PE(data=blob)
    cpu = Uc(UC_ARCH_X86, UC_MODE_32)
    cpu.mem_map(CODE, 0x2000)
    cpu.mem_write(CODE, pe.get_data(CODE - pe.OPTIONAL_HEADER.ImageBase, 0x2000))
    cpu.mem_map(0x200000, 0x30000)
    cpu.mem_write(IMAGE, initial)
    for segment in segments:
        text = segment.encode("ascii")
        cpu.mem_write(STRING, text)
        cpu.mem_write(STRING - 12, struct.pack("<I", len(text)))
        cpu.mem_write(FRAME - 24, struct.pack("<I", STRING))
        cpu.mem_write(FRAME + 12, struct.pack("<I", IMAGE))
        cpu.mem_write(FRAME + 11, bytes([int(segment[6:8], 16)]))
        cpu.reg_write(UC_X86_REG_EBP, FRAME)
        cpu.reg_write(UC_X86_REG_ESI, STRING)
        cpu.reg_write(UC_X86_REG_EDI, int(segment[0:2], 16))
        cpu.emu_start(0x404e1e, 0x404c4d, count=10000)
    return bytes(cpu.mem_read(IMAGE, len(initial)))


class UpdaterParserInstructionTest(unittest.TestCase):
    def test_extended_record_overwrites_reset_in_updater_instruction_slice(self):
        original = bytes.fromhex("02 37 05 02 0d 23 53 d1")
        self.assertEqual(execute_records(["020000040000FA"], original),
                         bytes.fromhex("00 00 05 02 0d 23 53 d1"))
        self.assertEqual(execute_records(["020000000237C5"], b"\xff" * 8),
                         bytes.fromhex("02 37 ff ff ff ff ff ff"))

    def test_generated_hex_survives_updater_record_write_instructions(self):
        with tempfile.TemporaryDirectory(prefix="updater-parser-") as directory:
            hexfile = Path(directory) / "candidate.hex"
            build(hexfile)
            self.assert_updater_roundtrip(hexfile, parse_hex(hexfile))

    def test_independent_zero_hold_survives_updater_record_write_instructions(self):
        with tempfile.TemporaryDirectory(prefix="updater-zero-hold-") as directory:
            hexfile = Path(directory) / "candidate_offline.hex"
            report = build_fixed(hexfile, mode="digital", deadzone_pulses=12, hold_ticks=0)
            self.assertTrue(report["angular_hold_interaction"]["independent_zero_hold_release"])
            self.assert_updater_roundtrip(hexfile, parse_hex(hexfile))

    def test_published_fixed_profiles_survive_updater_record_write_instructions(self):
        directory = Path(__file__).resolve().parents[1] / 'build'
        profiles = sorted(directory.glob('SS001_*_OFFLINE.hex'))
        self.assertGreaterEqual(len(profiles), 7)
        for hexfile in profiles:
            with self.subTest(profile=hexfile.name):
                self.assert_updater_roundtrip(hexfile, parse_hex(hexfile))

    def test_paged_overlay_survives_updater_record_write_instructions(self):
        extra, _ = link_paged_overlay()
        stock = parse_hex(STOCK)
        self.assertFalse(stock.keys() & extra.keys())
        with tempfile.TemporaryDirectory(prefix="updater-paged-") as directory:
            hexfile = Path(directory) / "paged-offline.hex"
            merged = stock | extra
            merged.update(patch_descriptor(merged, max(extra) + 1))
            merge_overlay(hexfile, extra, feature_descriptor=True)
            self.assertEqual(parse_hex(hexfile), merged)
            verify_descriptor_transfer(merged)
            self.assert_updater_roundtrip(hexfile, merged)

    def assert_updater_roundtrip(self, hexfile, image):
        expected = bytearray([255] * 0x4000)
        for address, value in image.items():
            expected[address] = value
        lines = hexfile.read_text(encoding="ascii").splitlines()
        self.assertEqual(lines[-1], ":00000001FF")
        actual = execute_records([line[1:] for line in lines[:-1]], bytes([255] * 0x4000))
        self.assertEqual(actual, bytes(expected))
        # Exercise the OEM transfer and retry code with deterministic API replies.
        machine = LoopMachine(EXE.read_bytes(), actual)
        result = machine.run(counter=0, enabled=0, erase=0, token_failures=1)
        self.assertEqual(bytes(machine.transmitted), actual)
        self.assertEqual(result["successful_data_blocks"], 2048)
        return bytes(machine.transmitted)


if __name__ == "__main__":
    unittest.main()
