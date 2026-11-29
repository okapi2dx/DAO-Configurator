"""Offline power-loss and slot corruption model for the TT settings journal."""

import unittest

from settings_journal import recover, stage, verified_commit
from tt_codec import TTSettings, encode


class JournalTests(unittest.TestCase):
    original = TTSettings(10, 0, 0, False)
    changed = TTSettings(5, 25, 30, True)

    def test_blank_boot_and_first_save(self):
        blank = bytes([0xFF] * 8)
        self.assertIsNone(recover(blank, blank))
        slot, record = stage(self.original, blank, blank)
        self.assertEqual(slot, 0)
        self.assertTrue(verified_commit(self.original, record, record))
        self.assertEqual(recover(record, blank).settings, self.original)

    def test_newer_slot_and_wraparound(self):
        self.assertEqual(recover(encode(self.original, 255),
                                 encode(self.changed, 0)).settings, self.changed)
        self.assertEqual(recover(encode(self.original, 0),
                                 encode(self.changed, 255)).settings, self.original)

    def test_interrupted_write_keeps_prior(self):
        old = encode(self.original, 6)
        blank = bytes([0xFF] * 8)
        slot, planned = stage(self.changed, old, blank)
        self.assertEqual(slot, 1)
        for cut in range(8):
            interrupted = planned[:cut] + blank[cut:]
            self.assertEqual(recover(old, interrupted).settings, self.original)
            self.assertFalse(verified_commit(self.changed, planned, interrupted))
        self.assertTrue(verified_commit(self.changed, planned, planned))
        self.assertEqual(recover(old, planned).settings, self.changed)

    def test_corruption_falls_back(self):
        first = encode(self.original, 3)
        newer = bytearray(encode(self.changed, 4))
        newer[4] ^= 1
        self.assertEqual(recover(first, bytes(newer)).settings, self.original)

    def test_slot_length_rejected(self):
        with self.assertRaises(ValueError):
            recover(b"", bytes(8))

    def test_next_slot_alternates(self):
        blank = bytes([0xFF] * 8)
        first_slot, first_record = stage(self.original, blank, blank)
        second_slot, second_record = stage(self.changed, first_record, blank)
        self.assertEqual((first_slot, second_slot), (0, 1))
        self.assertEqual(recover(first_record, second_record).sequence, 1)


if __name__ == "__main__":
    unittest.main()
