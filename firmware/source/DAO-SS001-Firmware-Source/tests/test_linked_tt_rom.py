"""Isolated SDCC link budget must not be mistaken for OEM-fit proof."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_linked_tt_rom import audit_link


class LinkedRomFeasibilityTests(unittest.TestCase):
    def test_standalone_link_includes_startup_and_discloses_ram(self):
        report = audit_link()
        self.assertEqual(report["status"], "PASS")
        # This SDCC 4.6.0 baseline includes first-save interruption recovery.
        # The device ROM limit is evaluated separately by the OEM gate.
        if " 4.6.0 " in report["toolchain"]:
            self.assertLessEqual(report["linked_mock_rom_bytes_including_startup"], 1973)
        self.assertGreater(report["linked_mock_rom_bytes_including_startup"],
                           report["isolated_module_cseg_sum"])
        self.assertGreater(report["linked_mock_map_dseg_bytes"], 0)
        self.assertGreater(report["linked_mock_xram_bytes"], 0)
        self.assertGreater(report["linked_mock_iram_stack_available_bytes"], 0)
        self.assertEqual(int(report["linked_mock_sp_start"], 16) + 1,
                         int(report["linked_mock_iram_stack_start"], 16))
        self.assertFalse(report["has_actual_oem_reuse_placement"])
        self.assertFalse(report["ram_collision_free_with_oem"])
        self.assertFalse(report["product_fits_in_oem_rom"])
        self.assertFalse(report["hardware_bringup_approved"])
        self.assertEqual(report["illustrative_over_unrecorded_bytes"],
                         report["linked_mock_rom_bytes_including_startup"] -
                         report["oem_unrecorded_app_bytes"])
        self.assertEqual(report["illustrative_over_largest_contiguous_bytes"],
                         report["linked_mock_rom_bytes_including_startup"] -
                         report["oem_largest_contiguous_unrecorded_app_bytes"])
        self.assertGreaterEqual(report["illustrative_over_largest_contiguous_bytes"],
                                report["illustrative_over_unrecorded_bytes"])


if __name__ == "__main__":
    unittest.main()
