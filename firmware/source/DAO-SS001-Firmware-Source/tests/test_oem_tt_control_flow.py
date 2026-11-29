import unittest

from audit_oem_tt_control_flow import inspect


class OEMTTControlFlowTests(unittest.TestCase):
    def test_both_tt_candidates_reachable_from_sensor_irq(self):
        report = inspect()
        self.assertEqual(report["sensor_irq"], "0x19A8")
        for address in ("0x19F2", "0x1A95"):
            self.assertEqual(report["branches"][address]["sensor_irq_path"][0], "0x19A8")
            self.assertEqual(report["branches"][address]["sensor_irq_path"][-1], address)

    def test_bit_writes_are_on_sensor_irq_path(self):
        report = inspect()
        self.assertEqual(report["reachable_bit_0x30_write_forms"], [
            {"pc": "0x19FF", "bytes": "92 30"},
            {"pc": "0x1AA2", "bytes": "92 30"},
        ])
        self.assertFalse(report["hardware_verified"])
        self.assertFalse(report["indirect_vendor_flow_verified"])

    def test_local_iram_0x6e_read(self):
        report = inspect()
        self.assertEqual(report["local_iram_0x6e_consumers"], [
            {"pointer_load": "0x1A05", "consumer": "0x1A07",
             "operation": "MOV A,@R0", "iram": "0x6E"},
        ])

    def test_two_sensor_comparison_sequences_are_pinned(self):
        report = inspect()
        comparisons = report["local_comparison_sequences"]
        self.assertEqual([item["start"] for item in comparisons], ["0x1A05", "0x1AA4"])
        self.assertEqual([item["candidate_subtraction"] for item in comparisons], [
            "0x6D - 0x6E", "incremented 0x6A - 0x6E",
        ])

    def test_comparison_branches_share_handler_continuation(self):
        report = inspect()
        self.assertEqual(report["shared_continuation"], "0x1B1F")
        self.assertEqual(report["comparison_branches"], [
            {"pc": "0x1A0E", "instruction": "JNC", "unsigned_condition": "0x6D >= 0x6E",
             "taken": "0x1A13", "fallthrough": "0x1A10"},
            {"pc": "0x1AB1", "instruction": "JC", "unsigned_condition": "0x6A < 0x6E",
             "taken": "0x1B1F", "fallthrough": "0x1AB3"},
        ])

    def test_opposite_direction_output_state_writes(self):
        writes = inspect()["candidate_output_state_writes"]
        self.assertEqual([item["pc"] for item in writes],
                         ["0x1A13", "0x1AB3", "0x1A24", "0x1AC4"])
        self.assertIn("increment 0x8B", writes[0]["observation"])
        self.assertIn("decrement 0x8B", writes[1]["observation"])

    def test_three_oem_mode_values_and_reset_sites_preserved(self):
        report = inspect()
        self.assertEqual(len(report["mode_0x86_conditional_paths"]), 6)
        self.assertEqual(report["state_reset_sites"], [
            {"pc": "0x2F83", "iram": "0x86"},
            {"pc": "0x2F8B", "iram": "0x85"},
            {"pc": "0x2FA3", "iram": "0x8B"},
            {"pc": "0x2CEE", "iram": "0x8B"},
        ])

    def test_tt_state_reaches_stock_transmit_fifo_write(self):
        self.assertEqual(inspect()["tt_transmit_candidate"], {
            "caller": "0x326A", "routine": "0x360E", "source_iram": "0x8B",
            "write_movx_register": "0xFFDC", "physical_usb_verified": False,
        })

    def test_normal_fifo_five_byte_packet_matches_length(self):
        self.assertEqual(inspect()["normal_fifo_packet"], {
            "length": 5,
            "bytes": ["IRAM 0x8B", "0x00", "IRAM 0x92", "IRAM 0x93", "0x00"],
            "hardware_verified": False,
        })

    def test_oem_mode_two_has_distinct_transmit_path(self):
        self.assertEqual(inspect()["usb_report_mode_paths"], {
            "iram_0x86_equals_2": {"routine": "0x227F", "length_register_0xFA": 0x31},
            "iram_0x86_other_values": {"routine": "0x360E", "length_register_0xFA": 0x05},
            "hardware_verified": False,
        })

    def test_oem_mode_two_fifo_prefix_differs_from_tt_path(self):
        self.assertEqual(inspect()["mode2_fifo_prefix"], {
            "routine": "0x227F", "fifo_register": "0xFFDC",
            "first_byte": "constant 0x01", "second_byte": "constant 0x00",
            "third_byte": "IRAM 0x92", "hardware_verified": False,
        })

    def test_oem_mode_two_fifo_followup_ram_sources(self):
        self.assertEqual(inspect()["mode2_fifo_followup"], {
            "start": "0x2301", "iram_indirect": ["0xAA", "0xA8"],
            "iram_direct": ["0x2F", "0x30", "0x2D", "0x2E"],
            "hardware_verified": False,
        })

    def test_oem_mode_two_fifo_direct_ram_block(self):
        self.assertEqual(inspect()["mode2_fifo_direct_block"], {
            "start": "0x231C", "iram_direct": [
                "0x33", "0x31", "0x34", "0x32", "0x39", "0x3A",
                "0x3B", "0x3C", "0x35", "0x36", "0x37", "0x38",
            ], "hardware_verified": False,
        })

    def test_oem_mode_two_fifo_tail_reaches_return(self):
        self.assertEqual(inspect()["mode2_fifo_tail"], {
            "start": "0x2340", "return_pc": "0x2374", "hardware_verified": False,
        })

    def test_oem_mode_two_fifo_count_matches_transmit_length(self):
        report = inspect()
        self.assertEqual(report["mode2_fifo_write_count"], 0x31)
        self.assertEqual(report["usb_report_mode_paths"]["iram_0x86_equals_2"]["length_register_0xFA"], 0x31)
