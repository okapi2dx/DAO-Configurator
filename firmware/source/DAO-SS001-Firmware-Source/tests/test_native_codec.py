"""Compare the compiled C implementation with the independent Python reference."""

import ctypes
import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tt_codec import TTSettings, decode, encode
from settings_journal import recover, stage


class NativeSettings(ctypes.Structure):
    _fields_ = [("sensitivity", ctypes.c_uint8), ("deadzone", ctypes.c_uint8),
                ("hold_ms", ctypes.c_uint8), ("digital", ctypes.c_uint8)]


class NativeCodecTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gcc = shutil.which("gcc")
        if gcc is None:
            raise unittest.SkipTest("gcc unavailable")
        # Windows holds DLL files open until the loading process exits.
        cls.tempdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(__file__).resolve().parents[1]
        output = Path(cls.tempdir.name) / "tt_codec.dll"
        subprocess.run([gcc, "-shared", "-O2", "-o", str(output),
                        str(root / "firmware" / "tt_codec.c"),
                        str(root / "firmware" / "tt_journal.c")], check=True,
                       capture_output=True, text=True)
        cls.library = ctypes.CDLL(str(output))
        cls.library.tt_encode.argtypes = [ctypes.POINTER(NativeSettings), ctypes.c_uint8,
                                          ctypes.POINTER(ctypes.c_uint8)]
        cls.library.tt_encode.restype = ctypes.c_uint8
        cls.library.tt_decode.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                                          ctypes.POINTER(NativeSettings),
                                          ctypes.POINTER(ctypes.c_uint8)]
        cls.library.tt_decode.restype = ctypes.c_uint8
        cls.library.tt_journal_recover.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                                                    ctypes.POINTER(ctypes.c_uint8),
                                                    ctypes.POINTER(NativeSettings),
                                                    ctypes.POINTER(ctypes.c_uint8)]
        cls.library.tt_journal_recover.restype = ctypes.c_uint8
        cls.library.tt_journal_stage.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                                                  ctypes.POINTER(ctypes.c_uint8),
                                                  ctypes.POINTER(NativeSettings),
                                                  ctypes.POINTER(ctypes.c_uint8)]
        cls.library.tt_journal_stage.restype = ctypes.c_uint8

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tempdir"):
            cls.tempdir.cleanup()

    def test_round_trip_matches_python(self):
        randomizer = random.Random(1234)
        for _ in range(512):
            settings = TTSettings(randomizer.randint(1, 10), randomizer.randrange(51),
                                  randomizer.randrange(256), bool(randomizer.getrandbits(1)))
            sequence = randomizer.randrange(256)
            c_settings = NativeSettings(settings.sensitivity, settings.deadzone,
                                        settings.hold_ms, int(settings.digital))
            record = (ctypes.c_uint8 * 8)()
            self.assertEqual(self.library.tt_encode(ctypes.byref(c_settings), sequence, record), 1)
            self.assertEqual(bytes(record), encode(settings, sequence))
            actual_settings = NativeSettings()
            actual_sequence = ctypes.c_uint8()
            self.assertEqual(self.library.tt_decode(record, ctypes.byref(actual_settings),
                                                     ctypes.byref(actual_sequence)), 1)
            self.assertEqual((actual_settings.sensitivity, actual_settings.deadzone,
                              actual_settings.hold_ms, bool(actual_settings.digital),
                              actual_sequence.value),
                             (settings.sensitivity, settings.deadzone, settings.hold_ms,
                              settings.digital, sequence))

    def test_corruption_and_validation(self):
        record = bytearray(encode(TTSettings(10, 0, 0, False)))
        for index in range(8):
            corrupt = record.copy()
            corrupt[index] ^= 1
            c_record = (ctypes.c_uint8 * 8).from_buffer_copy(corrupt)
            actual = NativeSettings(4, 5, 6, 1)
            sequence = ctypes.c_uint8(33)
            self.assertEqual(self.library.tt_decode(c_record, ctypes.byref(actual),
                                                     ctypes.byref(sequence)), 0)
            self.assertEqual((actual.sensitivity, actual.deadzone, actual.hold_ms,
                              actual.digital, sequence.value), (4, 5, 6, 1, 33))
        for sensitivity, digital in ((0, 0), (11, 0), (10, 4)):
            candidate = NativeSettings(sensitivity, 0, 0, digital)
            output = (ctypes.c_uint8 * 8)(*[0xAB] * 8)
            self.assertEqual(self.library.tt_encode(ctypes.byref(candidate), 0, output), 0)
            self.assertEqual(bytes(output), bytes([0xAB] * 8))
        candidate = NativeSettings(10, 51, 0, 0)
        output = (ctypes.c_uint8 * 8)(*[0xAB] * 8)
        self.assertEqual(self.library.tt_encode(ctypes.byref(candidate), 0, output), 0)
        self.assertEqual(bytes(output), bytes([0xAB] * 8))
        invalid_record = bytearray(encode(TTSettings(10, 50, 0, False)))
        invalid_record[4] = 51
        from tt_codec import checksum
        invalid_record[7] = checksum(invalid_record[:7])
        parsed = NativeSettings(4, 5, 6, 1)
        parsed_sequence = ctypes.c_uint8(33)
        self.assertEqual(self.library.tt_decode(
            (ctypes.c_uint8 * 8).from_buffer_copy(invalid_record),
            ctypes.byref(parsed), ctypes.byref(parsed_sequence)), 0)
        self.assertEqual((parsed.sensitivity, parsed.deadzone, parsed.hold_ms,
                          parsed.digital, parsed_sequence.value), (4, 5, 6, 1, 33))

    def test_journal_matches_python(self):
        randomizer = random.Random(20261122)
        blank = bytes([0xFF] * 8)
        for _ in range(512):
            one = TTSettings(randomizer.randint(1, 10), randomizer.randrange(51),
                             randomizer.randrange(256), bool(randomizer.getrandbits(1)))
            two = TTSettings(randomizer.randint(1, 10), randomizer.randrange(51),
                             randomizer.randrange(256), bool(randomizer.getrandbits(1)))
            first = encode(one, randomizer.randrange(256))
            second = encode(two, randomizer.randrange(256))
            if randomizer.getrandbits(1):
                first = blank
            if randomizer.getrandbits(1):
                second = blank
            expected = recover(first, second)
            result = NativeSettings()
            sequence = ctypes.c_uint8(0)
            slot = self.library.tt_journal_recover(
                (ctypes.c_uint8 * 8).from_buffer_copy(first),
                (ctypes.c_uint8 * 8).from_buffer_copy(second),
                ctypes.byref(result), ctypes.byref(sequence))
            self.assertEqual(slot, 2 if expected is None else expected.active_slot)
            if expected is not None:
                self.assertEqual((result.sensitivity, result.deadzone, result.hold_ms,
                                  bool(result.digital), sequence.value),
                                 (expected.settings.sensitivity, expected.settings.deadzone,
                                  expected.settings.hold_ms, expected.settings.digital,
                                  expected.sequence))

    def test_journal_stage_matches_python(self):
        randomizer = random.Random(20261123)
        blank = bytes([0xFF] * 8)
        for _ in range(512):
            settings = TTSettings(randomizer.randint(1, 10), randomizer.randrange(51),
                                  randomizer.randrange(256), bool(randomizer.getrandbits(1)))
            first = encode(settings, randomizer.randrange(256)) if randomizer.getrandbits(1) else blank
            second = encode(settings, randomizer.randrange(256)) if randomizer.getrandbits(1) else blank
            expected_slot, expected_record = stage(settings, first, second)
            c_settings = NativeSettings(settings.sensitivity, settings.deadzone,
                                        settings.hold_ms, int(settings.digital))
            output = (ctypes.c_uint8 * 8)()
            slot = self.library.tt_journal_stage(
                (ctypes.c_uint8 * 8).from_buffer_copy(first),
                (ctypes.c_uint8 * 8).from_buffer_copy(second),
                ctypes.byref(c_settings), output)
            self.assertEqual((slot, bytes(output)), (expected_slot, expected_record))

    def test_journal_sequence_boundaries_and_invalid_slots(self):
        first_setting = TTSettings(3, 2, 1, False)
        second_setting = TTSettings(9, 50, 255, True)
        invalid = bytes([0xFF] * 8)
        for first_sequence in (0, 127, 128, 254, 255):
            first = encode(first_setting, first_sequence)
            for distance in (0, 1, 127, 128, 129, 255):
                second = encode(second_setting, (first_sequence + distance) & 0xFF)
                for left, right in ((first, second), (invalid, second),
                                    (first, invalid), (invalid, invalid)):
                    with self.subTest(first_sequence=first_sequence,
                                      distance=distance, has_first=left != invalid,
                                      has_second=right != invalid):
                        expected = recover(left, right)
                        settings = NativeSettings(77, 78, 79, 80)
                        sequence = ctypes.c_uint8(81)
                        slot = self.library.tt_journal_recover(
                            (ctypes.c_uint8 * 8).from_buffer_copy(left),
                            (ctypes.c_uint8 * 8).from_buffer_copy(right),
                            ctypes.byref(settings), ctypes.byref(sequence))
                        self.assertEqual(slot, 2 if expected is None else expected.active_slot)
                        if expected is None:
                            self.assertEqual((settings.sensitivity, settings.deadzone,
                                              settings.hold_ms, settings.digital,
                                              sequence.value), (77, 78, 79, 80, 81))
                        else:
                            self.assertEqual((settings.sensitivity, settings.deadzone,
                                              settings.hold_ms, bool(settings.digital),
                                              sequence.value),
                                             (expected.settings.sensitivity,
                                              expected.settings.deadzone,
                                              expected.settings.hold_ms,
                                              expected.settings.digital,
                                              expected.sequence))


if __name__ == "__main__":
    unittest.main()
