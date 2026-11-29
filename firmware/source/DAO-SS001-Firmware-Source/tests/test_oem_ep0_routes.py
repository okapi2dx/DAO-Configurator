"""Regression gate for untouched OEM SET/GET Feature setup behavior."""
import sys
import re
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from audit_oem_ep0_routes import audit
from audit_oem_output_receive import audit as audit_output_data


class OemEp0RoutesTests(unittest.TestCase):
    def test_stock_set_feature_rejects_id_zero_and_one(self):
        result = audit()
        self.assertEqual(result["synthetic_cases_checked"], 1296)
        self.assertEqual(result["report_types_checked"], [1, 2, 3])
        self.assertEqual(result["requested_lengths"], [0, 1, 7, 8, 9, 64])
        self.assertEqual(
            result["set_report_accepted_ids_all_modes_interfaces"],
            ["0xEF", "0xF4", "0xF5", "0xF8"],
        )
        self.assertFalse(result["set_report_id_0_or_1_accepted"])
        self.assertFalse(result["oem_hid_feature_exchange_qualified"])
        self.assertFalse(result["rx_length_ready_and_irq_abi_verified"])
        self.assertFalse(result["real_device_tested"])
        self.assertFalse(result["oem_hex_modified"])
        configurator_source = Path(r"C:\Users\mroka\Beef-Board-Configurator\beef-config\src\lib\types\ss001-tt-profile.ts")
        if configurator_source.exists():
            match = re.search(r"export const SS001_TT_REPORT_ID\s*=\s*(\d+)", configurator_source.read_text(encoding="utf-8"))
            self.assertIsNotNone(match)
            self.assertEqual(int(match.group(1)), result["configurator_feature_report_id"])
        self.assertFalse(result["configurator_report_id_accepted_by_stock_feature_set"])
        self.assertTrue(result["oem_output_set_report_accepts_id_0_in_mode_0"])
        self.assertTrue(result["oem_output_set_report_accepts_id_1_in_mode_1"])
        self.assertTrue(result["oem_input_set_report_rejected"])
        self.assertEqual(result["oem_input_get_fixed_synthetic_bytes"], 49)
        self.assertTrue(result["oem_output_get_follows_requested_length"])
        self.assertEqual(len(result["other_get_routes"]), 432)

    def test_mode_one_f5_get_overlength_is_recorded(self):
        result = audit()
        anomalies = result["get_mode_1_f5_excess_fifo_cases"]
        self.assertTrue(result["get_mode_1_f5_exceeds_requested_length"])
        self.assertEqual(len(anomalies), 18)
        self.assertEqual(
            {(item["requested_bytes"], item["synthetic_fifo_written_bytes"])
             for item in anomalies},
            {(length, length + 10) for length in (0, 1, 7, 8, 9, 64)},
        )

    def test_output_id_one_setup_acceptance_does_not_qualify_eight_byte_profile(self):
        setup = audit()
        data = audit_output_data()
        self.assertEqual(setup["oem_mode_1_output_set_id_1_pending_lengths"],
                         [0, 1, 7, 8, 9, 64])
        self.assertFalse(setup["oem_mode_1_output_set_id_1_setup_length_filtered"])
        self.assertFalse(setup["oem_mode_1_output_set_id_1_rx_fifo_qualified"])
        self.assertEqual(data["mode_1_reads_with_twenty_byte_fifo"], 20)
        self.assertFalse(data["setup_length_filtered"])
        self.assertFalse(data["actual_receive_length_ready_irq_proven"])


if __name__ == "__main__":
    unittest.main()
