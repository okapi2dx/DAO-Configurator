"""Host-only end-to-end tests for the minimal EEPROM slot orchestration."""

import ctypes
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

from tt_codec import TTSettings


FAKE_SLOT_IO = r"""
#include <stdint.h>
#include "tt_codec.h"

uint8_t fake_eeprom[16];
uint8_t fake_read_fail = 255;
uint8_t fake_write_fail_after = 255;
uint8_t fake_corrupt_after_write = 0;
uint8_t fake_written = 0;
uint8_t fake_writes = 0;

void fake_reset(void) {
    uint8_t i;
    for (i = 0; i < 16; i++) fake_eeprom[i] = 0xff;
    fake_read_fail = 255;
    fake_write_fail_after = 255;
    fake_corrupt_after_write = 0;
    fake_written = 0;
    fake_writes = 0;
}

uint8_t tt_slot_read(uint8_t slot, uint8_t *record) {
    uint8_t i;
    if (slot > 1 || slot == fake_read_fail) return 0;
    for (i = 0; i < 8; i++) record[i] = fake_eeprom[slot * 8 + i];
    if (fake_written && fake_corrupt_after_write) record[3] ^= 1;
    return 1;
}

uint8_t tt_slot_write(uint8_t slot, const uint8_t *record) {
    uint8_t i;
    if (slot > 1) return 0;
    ++fake_writes;
    /* Explicitly invalidate the old slot before writing the payload. */
    fake_eeprom[slot * 8] = 0;
    if (fake_write_fail_after == 0) return 0;
    for (i = 1; i < 8; i++) {
        fake_eeprom[slot * 8 + i] = record[i];
        if (fake_write_fail_after == i) return 0;
    }
    /* Marker is the last committed byte. */
    fake_eeprom[slot * 8] = record[0];
    fake_written = 1;
    return 1;
}
"""


class NativeSettings(ctypes.Structure):
    _fields_ = [("sensitivity", ctypes.c_uint8), ("deadzone", ctypes.c_uint8),
                ("hold_ms", ctypes.c_uint8), ("digital", ctypes.c_uint8)]


class PersistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gcc = shutil.which("gcc")
        if gcc is None:
            raise unittest.SkipTest("gcc unavailable")
        cls.tempdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(__file__).resolve().parents[1]
        stub = Path(cls.tempdir.name) / "slot_io.c"
        stub.write_text(FAKE_SLOT_IO, encoding="ascii")
        output = Path(cls.tempdir.name) / "persist.dll"
        subprocess.run([gcc, "-shared", "-O2", "-I", str(root / "firmware"),
                        "-o", str(output), str(stub),
                        str(root / "firmware" / "tt_codec.c"),
                        str(root / "firmware" / "tt_journal.c"),
                        str(root / "firmware" / "tt_persist.c")],
                       check=True, capture_output=True, text=True)
        cls.lib = ctypes.CDLL(str(output))
        cls.lib.fake_reset.argtypes = []
        cls.lib.fake_reset.restype = None
        cls.lib.tt_persist_load.argtypes = [ctypes.POINTER(NativeSettings)]
        cls.lib.tt_persist_load.restype = ctypes.c_uint8
        cls.lib.tt_persist_save.argtypes = [ctypes.POINTER(NativeSettings)]
        cls.lib.tt_persist_save.restype = ctypes.c_uint8
        cls.eeprom = (ctypes.c_uint8 * 16).in_dll(cls.lib, "fake_eeprom")
        cls.read_fail = ctypes.c_uint8.in_dll(cls.lib, "fake_read_fail")
        cls.write_fail = ctypes.c_uint8.in_dll(cls.lib, "fake_write_fail_after")
        cls.readback_corrupt = ctypes.c_uint8.in_dll(cls.lib, "fake_corrupt_after_write")
        cls.writes = ctypes.c_uint8.in_dll(cls.lib, "fake_writes")

    @classmethod
    def tearDownClass(cls):
        if hasattr(cls, "tempdir"):
            cls.tempdir.cleanup()

    def setUp(self):
        self.lib.fake_reset()

    def save(self, sensitivity, deadzone=0, hold_ms=0, digital=0):
        return self.lib.tt_persist_save(NativeSettings(sensitivity, deadzone, hold_ms, digital))

    def load(self):
        settings = NativeSettings(99, 99, 99, 99)
        ok = self.lib.tt_persist_load(ctypes.byref(settings))
        return ok, (settings.sensitivity, settings.deadzone,
                    settings.hold_ms, settings.digital)

    def test_blank_then_save_and_reload_four_fields(self):
        self.assertEqual(self.load(), (1, (10, 0, 0, 0)))
        self.assertEqual(self.save(7, 34, 200, 1), 1)
        self.assertEqual(self.load(), (1, (7, 34, 200, 1)))
        self.assertEqual(self.save(10, 50, 0, 0), 1)
        self.assertEqual(self.load(), (1, (10, 50, 0, 0)))

    def test_all_digital_reverse_modes_survive_repeated_load(self):
        # Simulate independent configuration readback after a saved write.
        # Actual device power-cycle retention still requires hardware proof.
        for mode in range(4):
            self.lib.fake_reset()
            requested = (mode + 1, 50 - mode, 255 - mode, mode)
            self.assertEqual(self.save(*requested), 1)
            saved = bytes(self.eeprom)
            self.read_fail.value = 255
            self.write_fail.value = 255
            self.readback_corrupt.value = 0
            self.assertEqual(self.load(), (1, requested))
            self.assertEqual(bytes(self.eeprom), saved)
            self.assertEqual(self.writes.value, 1)

    def test_sequence_wrap(self):
        for index in range(260):
            self.assertEqual(self.save(index % 10 + 1, index % 51, index % 256,
                                       index % 2), 1)
        self.assertEqual(self.load(), (1, (10, 4, 3, 1)))

    def test_corrupted_new_slot_recovers_previous(self):
        self.assertEqual(self.save(3), 1)
        self.assertEqual(self.save(5), 1)
        self.eeprom[8 + 4] ^= 1
        self.assertEqual(self.load(), (1, (3, 0, 0, 0)))

    def test_interrupted_inactive_slot_overwrite_recovers_previous(self):
        for interrupted_at in range(8):
            self.lib.fake_reset()
            self.assertEqual(self.save(3), 1)
            self.assertEqual(self.save(5), 1)
            self.write_fail.value = interrupted_at
            self.assertEqual(self.save(8, 40, 55, 1), 0)
            self.assertEqual(self.load(), (1, (5, 0, 0, 0)))

    def test_interrupted_first_save_can_be_retried(self):
        for interrupted_at in range(8):
            self.lib.fake_reset()
            self.write_fail.value = interrupted_at
            self.assertEqual(self.save(8, 40, 55, 1), 0)
            self.assertEqual(self.load(), (1, (10, 0, 0, 0)))
            self.write_fail.value = 255
            self.assertEqual(self.save(8, 40, 55, 1), 1)
            self.assertEqual(self.load(), (1, (8, 40, 55, 1)))

    def test_interrupted_first_save_requires_erased_second_slot_and_known_header(self):
        for address, value in ((1, 2), (2, 1), (15, 0)):
            self.lib.fake_reset()
            self.write_fail.value = 3
            self.assertEqual(self.save(8, 40, 55, 1), 0)
            self.eeprom[address] = value
            self.assertEqual(self.load(), (0, (99, 99, 99, 99)))

    def test_read_fault_blocks_writes(self):
        for slot in (0, 1):
            self.lib.fake_reset()
            self.read_fail.value = slot
            self.assertEqual(self.save(2), 0)
            self.assertEqual(self.writes.value, 0)

    def test_failed_read_preserves_output_and_previously_saved_record(self):
        self.assertEqual(self.save(4, 27, 125, 1), 1)
        expected = bytes(self.eeprom)
        for slot in (0, 1):
            self.read_fail.value = slot
            output = NativeSettings(91, 92, 93, 94)
            self.assertEqual(self.lib.tt_persist_load(ctypes.byref(output)), 0)
            self.assertEqual((output.sensitivity, output.deadzone,
                              output.hold_ms, output.digital), (91, 92, 93, 94))
            self.assertEqual(bytes(self.eeprom), expected)
        self.read_fail.value = 255
        self.assertEqual(self.load(), (1, (4, 27, 125, 1)))

    def test_blank_defaults_do_not_write_and_corrupt_storage_stays_invalid(self):
        self.assertEqual(self.load(), (1, (10, 0, 0, 0)))
        self.assertEqual(self.writes.value, 0)
        self.eeprom[3] = 0
        self.assertEqual(self.load(), (0, (99, 99, 99, 99)))
        self.lib.fake_reset()
        self.read_fail.value = 1
        self.assertEqual(self.load(), (0, (99, 99, 99, 99)))

    def test_write_readback_mismatch_is_failure(self):
        self.readback_corrupt.value = 1
        self.assertEqual(self.save(2, 3, 4, 1), 0)

    def test_readback_transport_corruption_after_commit_returns_failure(self):
        self.assertEqual(self.save(3, 20, 45, 1), 1)
        self.readback_corrupt.value = 1
        self.assertEqual(self.save(9, 50, 255, 0), 0)
        self.readback_corrupt.value = 0
        # The fake corrupts only the transport read, not the committed slot.
        # A failed ACK cannot guarantee that the EEPROM write was rolled back.
        self.assertEqual(self.load(), (1, (9, 50, 255, 0)))

    def test_rev9650_record_is_never_overwritten(self):
        # A real REV9650 record occupies both eight-byte mock slots.
        record = bytes.fromhex("A5 02 B9 0B E3 96 74 01 03 07 23 0C E2 04 89 7A")
        for start in (0, 8):
            self.lib.fake_reset()
            if start == 0:
                self.eeprom[:] = record
            else:
                self.eeprom[8:16] = record[:8]
            before = bytes(self.eeprom)
            self.assertEqual(self.save(2), 0)
            self.assertEqual(self.writes.value, 0)
            self.assertEqual(bytes(self.eeprom), before)

    def test_invalid_settings_preserve_eeprom(self):
        self.assertEqual(self.save(2), 1)
        before = bytes(self.eeprom)
        self.assertEqual(self.save(11), 0)
        self.assertEqual(self.save(5, 51), 0)
        self.assertEqual(bytes(self.eeprom), before)


if __name__ == "__main__":
    unittest.main()
