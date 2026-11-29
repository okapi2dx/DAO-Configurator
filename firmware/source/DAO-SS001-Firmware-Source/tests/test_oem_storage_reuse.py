import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_oem_storage_reuse import audit


class StorageReuseEvidenceTest(unittest.TestCase):
    def test_historical_retention_does_not_approve_oem_settings_partition(self):
        result = audit()
        self.assertTrue(result["historical_usb_reconnect_readback"])
        self.assertTrue(result["diagnostic_slot_overlaps_updater_window"])
        self.assertEqual(result["known_stock_settings_region"], "0x3FE8..0x3FED")
        self.assertFalse(result["historical_settings_applied"])
        self.assertFalse(result["oem_storage_partition_qualified"])
        self.assertEqual([slot["start"] for slot in result["proposed_two_slot_journal"]],
                         ["0x3F80", "0x3F88"])
        self.assertTrue(all(slot["nominal_updater_window_overlap"]
                            for slot in result["proposed_two_slot_journal"]))
        self.assertFalse(result["proposed_two_slot_journal_qualified"])
        self.assertFalse(result["hardware_bringup_approved"])


if __name__ == "__main__":
    unittest.main()
