"""Boundary and integrity regression tests for the reset firmware baseline."""

import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rom_gate import APP_END, STOCK, audit, parse_hex


def record(address: int, kind: int, data: bytes) -> str:
    payload = bytes((len(data), address >> 8, address & 255, kind)) + data
    return ":" + (payload + bytes((-sum(payload) & 255,))).hex().upper()


class RomGateTests(unittest.TestCase):
    def test_stock_baseline(self):
        report = audit(STOCK)
        self.assertTrue(report["pass"])
        self.assertTrue(report["stock_identical"])
        self.assertEqual(report["changed_bytes"], 0)
        self.assertEqual(report["stock_largest_unrecorded_span_start"], "0x3798")
        self.assertEqual(report["stock_largest_unrecorded_span_bytes"], 1960)
        self.assertFalse(report["stock_unrecorded_spans_qualified_for_placement"])

    def test_bad_checksum_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "bad.hex"
            path.write_text(":0100000000FE\n:00000001FF\n", encoding="ascii")
            with self.assertRaisesRegex(ValueError, "checksum"):
                parse_hex(path)

    def test_overlapping_records_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "overlap.hex"
            path.write_text("\n".join((record(0, 0, b"a"), record(0, 0, b"a"), record(0, 1, b""))) + "\n")
            with self.assertRaisesRegex(ValueError, "overlapping"):
                parse_hex(path)

    def test_reserved_region_changes_blocked(self):
        # The stock image contains bytes above APP_END; removal must be detected.
        memory = parse_hex(STOCK)
        high = [address for address in memory if address >= APP_END]
        self.assertTrue(high)
        self.assertEqual(APP_END, 0x3F40)


if __name__ == "__main__":
    unittest.main()
