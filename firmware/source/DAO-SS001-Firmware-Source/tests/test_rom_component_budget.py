"""Ensure the SDCC .rel parser never treats missing data as zero ROM use."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from rom_component_budget import measure, parse_rel_areas


class RomComponentBudgetTests(unittest.TestCase):
    def test_overhead_uses_contiguous_span_instead_of_sum_of_holes(self):
        report = measure()
        self.assertEqual(report["stock_unrecorded_app_bytes"], 1962)
        self.assertEqual(report["largest_contiguous_unrecorded_span_bytes"], 1960)
        self.assertEqual(report["estimated_code_overhead_budget_bytes"],
                         max(0, 1960 - report["component_cseg_sum_bytes"]))
        self.assertFalse(report["physical_rom_placement_qualified"])

    def test_segment_sizes_are_hex_and_missing_ram_segments_default_to_zero(self):
        areas = parse_rel_areas("A CSEG size 1F3 flags 20 addr 0\nA XSEG size 29 flags 40 addr 0\n")
        self.assertEqual(areas["CSEG"], 499)
        self.assertEqual(areas["XSEG"], 41)
        self.assertEqual(areas["DSEG"], 0)

    def test_missing_or_duplicate_code_segment_fails(self):
        with self.assertRaises(ValueError):
            parse_rel_areas("A DSEG size 3 flags 0 addr 0\n")
        with self.assertRaises(ValueError):
            parse_rel_areas("A CSEG size 10 flags 20 addr 0\nA CSEG size 11 flags 20 addr 0\n")


if __name__ == "__main__":
    unittest.main()
