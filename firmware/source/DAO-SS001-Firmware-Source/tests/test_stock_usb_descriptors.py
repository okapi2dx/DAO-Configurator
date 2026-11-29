"""Pin descriptor inventory to the immutable stock image."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_stock_usb_descriptors import inventory
from rom_gate import STOCK, parse_hex


class StockUsbDescriptorsTests(unittest.TestCase):
    def test_stock_descriptor_candidates_are_stable(self):
        result = inventory(parse_hex(STOCK))
        self.assertEqual(
            [(row["address"], row["vid"], row["pid"]) for row in result["device_descriptors"]],
            [
                ("0x0046", "0x054C", "0x0268"),
                ("0x0427", "0x1CCF", "0x8048"),
                ("0x0494", "0x034C", "0x0368"),
            ],
        )
        self.assertEqual(len(result["hid_descriptors"]), 7)
        self.assertFalse(result["feature_report_id_and_length_qualified"])

    def test_truncated_descriptors_are_ignored(self):
        self.assertEqual(inventory({0: 18, 1: 1})["device_descriptors"], [])
        self.assertEqual(inventory({0: 9, 1: 0x21})["hid_descriptors"], [])


if __name__ == "__main__":
    unittest.main()
