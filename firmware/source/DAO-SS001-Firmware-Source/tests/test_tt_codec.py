"""Round-trip, boundary and corruption tests of the offline TT record."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tt_codec import TTSettings, checksum, decode, encode


class TTCodecTests(unittest.TestCase):
    def test_round_trip_boundaries(self):
        for sensitivity in (1, 10):
            for deadzone in (0, 50):
                for hold_ms in (0, 255):
                    for digital in (False, True):
                        settings = TTSettings(sensitivity, deadzone, hold_ms, digital)
                        self.assertEqual(decode(encode(settings, 255)), (settings, 255))

    def test_invalid_values(self):
        invalid = (TTSettings(0, 0, 0, False), TTSettings(11, 0, 0, False),
                   TTSettings(10, -1, 0, False), TTSettings(10, 51, 0, False),
                   TTSettings(10, 0, -1, False), TTSettings(10, 0, 256, False),
                   TTSettings(10, 0, 0, 1), TTSettings(True, 0, 0, False))
        for settings in invalid:
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                encode(settings)

    def test_corrupted_payload_rejected(self):
        payload = bytearray(encode(TTSettings(10, 0, 0, False)))
        for index in range(len(payload)):
            damaged = payload.copy()
            damaged[index] ^= 0x01
            with self.subTest(index=index), self.assertRaises(ValueError):
                decode(bytes(damaged))

    def test_truncated_unknown_flags_and_invalid_fields(self):
        payload = bytearray(encode(TTSettings(10, 0, 0, False)))
        with self.assertRaises(ValueError):
            decode(payload[:-1])
        for field, value in ((6, 4), (3, 0), (3, 11)):
            damaged = payload.copy()
            damaged[field] = value
            damaged[7] = checksum(damaged[:-1])
            with self.subTest(field=field), self.assertRaises(ValueError):
                decode(bytes(damaged))


if __name__ == "__main__":
    unittest.main()
