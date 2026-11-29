"""Guard stock Output receive behavior before choosing a Configurator hook."""

import unittest

from audit_oem_output_receive import audit


class OEMOutputReceiveTests(unittest.TestCase):
    def test_stock_output_receive_requires_fixed_fifo_depth(self):
        result = audit()
        self.assertEqual(result["synthetic_cases"], 32)
        self.assertEqual(result["eight_byte_fifo_short_cases"], 16)
        self.assertTrue(result["eight_byte_fifo_underflow_detected"])
        self.assertEqual(set(result["eight_byte_fifo_short_behavior_by_mode"]), {"0", "1"})
        self.assertTrue(all(item["setup_length_invariant"] for item in
                            result["eight_byte_fifo_short_behavior_by_mode"].values()))
        self.assertEqual(result["mode_0_reads_with_ten_byte_fifo"], 10)
        self.assertEqual(result["mode_1_reads_with_twenty_byte_fifo"], 20)
        self.assertFalse(result["setup_length_filtered"])
        self.assertFalse(result["actual_receive_length_ready_irq_proven"])
        self.assertFalse(result["device_qualified"])

    def test_output_receive_does_not_touch_candidate_tt_state_in_emulator(self):
        result = audit()
        for memory in result["synthetic_post_receive_memory_changes_by_mode"].values():
            self.assertEqual(memory["xram_changed_bytes"], 0)
            self.assertTrue({"4A", "4B", "4C", "4D"}.issubset(
                set(memory["lower_iram_changed_addresses"])))
            self.assertTrue({"AF", "B0", "B1", "B2"}.issubset(
                set(memory["upper_iram_changed_addresses"])))
            self.assertFalse({"6A", "6D", "6E", "85", "86", "8B"}.intersection(
                memory["lower_iram_changed_addresses"] +
                memory["upper_iram_changed_addresses"]))
