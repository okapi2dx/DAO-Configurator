"""Round-trip and interrupted write tests for the new logical settings record."""

import unittest

from fine_timing_record import RECORD_BYTES, TimingSettings, decode, encode, migrate_gain, newest, save


class PowerCut(RuntimeError):
    pass


class FineTimingRecordTest(unittest.TestCase):
    def test_all_gain_values_and_legacy_migration(self):
        for gain in range(2001):
            settings = TimingSettings(gain, 255, (0, 1, 2, 127, 159, 160, 255))
            self.assertEqual(decode(encode(settings, 254)), (settings, 254))
        for legacy in range(21):
            self.assertEqual(migrate_gain(legacy).gain_milli, legacy * 100)

    def test_every_interruption_preserves_preceding_record(self):
        original = migrate_gain(7)
        last_unselected = migrate_gain(5)
        updated = TimingSettings(1234, 0, (1, 3, 5, 50, 100, 160, 200))
        first = encode(original, 255)
        stale = encode(last_unselected, 254)
        for allowed_writes in range(RECORD_BYTES + 2):
            memory = [bytearray(first), bytearray(stale)]
            remaining = allowed_writes

            def read(slot, offset):
                return memory[slot][offset]

            def write(slot, offset, value):
                nonlocal remaining
                if not remaining:
                    raise PowerCut
                remaining -= 1
                memory[slot][offset] = value

            if allowed_writes <= RECORD_BYTES:
                with self.assertRaises(PowerCut):
                    save(read, write, updated)
                self.assertEqual(newest(tuple(memory)), (0, original, 255))
            else:
                self.assertTrue(save(read, write, updated))
                self.assertEqual(newest(tuple(memory)), (1, updated, 0))
            self.assertEqual(memory[0], first)

    def test_single_bit_corruption_and_erased_slots(self):
        record = encode(migrate_gain(16), 128)
        for byte in range(RECORD_BYTES):
            for bit in range(8):
                corrupted = bytearray(record)
                corrupted[byte] ^= 1 << bit
                with self.assertRaises(ValueError):
                    decode(corrupted)
        empty = b'\xff' * RECORD_BYTES
        self.assertIsNone(newest((empty, empty)))


if __name__ == '__main__':
    unittest.main()

