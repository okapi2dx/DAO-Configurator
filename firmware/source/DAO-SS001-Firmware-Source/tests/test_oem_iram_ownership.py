"""Regression guard for bounded OEM IRQ RAM ownership evidence."""
import unittest

from audit_oem_iram_ownership import inspect, trace_unique_dptr, classify_dynamic_movx
from rom_gate import EXPECTED_SHA256


class OemIramOwnershipTests(unittest.TestCase):
    def test_unique_fallthrough_dptr_trace_stops_at_unsafe_instruction(self):
        nodes = {
            0: {"bytes": "90 12 34", "length": 3, "flow": "next"},
            3: {"bytes": "74 01", "length": 2, "flow": "next"},
            5: {"bytes": "f0", "length": 1, "flow": "next"},
            6: {"bytes": "a3", "length": 1, "flow": "next"},
            7: {"bytes": "e0", "length": 1, "flow": "next"},
        }
        incoming = {3: {0}, 5: {3}, 6: {5}, 7: {6}}
        self.assertEqual(trace_unique_dptr(nodes, incoming, 5), (0x1234, 0, 0))
        self.assertEqual(trace_unique_dptr(nodes, incoming, 7), (0x1235, 0, 1))
        self.assertIsNone(trace_unique_dptr(nodes, {**incoming, 7: {6, 3}}, 7))
        nodes[3] = {"bytes": "75 82 ff", "length": 3, "flow": "next"}
        self.assertIsNone(trace_unique_dptr(nodes, {6: {3}}, 6))
        nodes[3] = {"bytes": "12 20 00", "length": 3, "flow": "call"}
        self.assertIsNone(trace_unique_dptr(nodes, {6: {3}}, 6))

    def test_unchanged_stock_irq_graph_and_memory_accesses(self):
        result = inspect()
        self.assertEqual(result["stock_hex_sha256"], EXPECTED_SHA256)
        self.assertEqual(result["verified_instruction_boundaries"], 6135)
        self.assertEqual(len(result["graph_entrypoints"]), 5)
        self.assertEqual(len(result["usb_iram_explicit_write_addresses"]), 25)
        self.assertEqual(len(result["usb_vs_other_irq_explicit_write_intersection"]), 10)
        self.assertFalse(result["physical_memory_ownership_verified"])
        self.assertFalse(result["irq_stack_and_register_bank_abi_verified"])
        self.assertFalse(result["indirect_iram_and_xdata_access_resolved"])
        self.assertFalse(result["xdata_address_coverage_complete"])
        usb = result["graph_entrypoints"]["usb_irq"]
        self.assertEqual(len(usb["xdata_immediate_dptr_access_sites"]), 8)
        self.assertEqual(len(usb["xdata_address_unresolved_movx_sites"]), 131)
        self.assertEqual(result["usb_xdata_immediate_dptr_write_addresses"], ["0xFFDC"])
        self.assertEqual(result["usb_vs_other_irq_immediate_dptr_xdata_write_intersection"], [])
        self.assertEqual(len(usb["xdata_unique_fallthrough_dptr_candidates"]), 137)
        self.assertEqual({site["xdata_candidate"] for site in
                          usb["xdata_unique_fallthrough_dptr_candidates"]}, {"0xFFDC"})
        self.assertEqual(usb["xdata_unique_fallthrough_unresolved_movx_dptr_sites"],
                         ["0x29CD"])
        self.assertEqual(usb["xdata_indirect_ri_sites"],
                         [{"pc": "0x29D6", "access": "read", "register": "R1"}])
        origins = usb["xdata_dynamic_register_origin_evidence"]
        self.assertEqual({site["pc"] for site in origins}, {"0x29CD", "0x29D6"})
        self.assertTrue(all(not site["resolved_address"] for site in origins))
        caller = result["usb_dynamic_movx_caller"]
        self.assertEqual(caller["call_sites"], ["0x3070"])
        self.assertTrue(caller["transfer_loop_verified"])
        self.assertFalse(caller["source_address_resolved"])
        self.assertIn("0x58", caller["register_source"])
        self.assertIn("incremented", caller["pointer_progression"])
        initializers = result["usb_source_pointer_immediate_initializers"]
        self.assertGreaterEqual(len(initializers), 30)
        self.assertEqual(initializers[0]["pc"], "0x17C9")
        self.assertEqual(initializers[0]["bytes_56_57_58"], [0xFF, 0, 0x46])
        self.assertTrue(all(len(site["bytes_56_57_58"]) == 3 for site in initializers))
        summary = result["usb_source_pointer_literal_summary"]
        self.assertEqual(summary["literal_high_byte_counts"], {"0xFF": len(initializers)})
        self.assertFalse(summary["low_16_bit_values_are_physical_addresses"])
        self.assertGreater(summary["unique_low_16_bit_values"], 0)
        matches = result["usb_pointer_descriptor_correlations"]
        self.assertEqual(matches["match_count"], 8)
        self.assertEqual(matches["remaining_initializer_count"], len(initializers) - 8)
        self.assertFalse(matches["oem_code_or_data_mapping_confirmed"])
        self.assertEqual(matches["exact_descriptor_start_matches"][0], {
            "initializer_pc": "0x17C9", "literal_16_bit_offset": "0x0046",
            "descriptor_kind": "device",
        })
        classified = result["usb_pointer_literal_classification"]
        self.assertEqual(sum(classified["counts"].values()), len(initializers))
        self.assertEqual(classified["counts"]["device"], 3)
        self.assertEqual(classified["counts"]["hid"], 5)
        self.assertFalse(classified["runtime_descriptor_routing_verified"])
        bounds = result["usb_descriptor_pointer_bounds"]
        self.assertFalse(bounds["runtime_transfer_length_verified"])
        self.assertEqual(len(bounds["records"]), 18)
        self.assertTrue(all(item["declared_length"] > 0 for item in bounds["records"]))
        configurations = [item for item in bounds["records"]
                          if item["kind"] == "configuration_candidate"]
        self.assertEqual(len(configurations), 3)
        self.assertTrue(all(item["configuration_structure_complete"]
                            for item in configurations))
        self.assertTrue(all(item["configuration_interface_layout_consistent"]
                            for item in configurations))
        self.assertTrue(all(item["configuration_descriptors"][0]["type"] == 2
                            for item in configurations))
        reports = result["hid_report_candidate_spans"]
        self.assertFalse(reports["runtime_hid_report_routing_verified"])
        self.assertEqual(len(reports["records"]), 5)
        self.assertTrue(all(item["span_matches_hid_declared_length"]
                            for item in reports["records"]))
        self.assertTrue(all(item["all_span_bytes_present"]
                            for item in reports["records"]))
        self.assertFalse(result["physical_memory_ownership_verified"])
        for irq in result["graph_entrypoints"].values():
            for site in irq["xdata_immediate_dptr_access_sites"]:
                self.assertRegex(site["pc"], r"^0x[0-9A-F]{4}$")
                self.assertRegex(site["xdata"], r"^0x[0-9A-F]{4}$")
                self.assertIn(site["access"], ("read", "write"))
        self.assertFalse(result["safe_patch_or_hex_approved"])


if __name__ == "__main__":
    unittest.main()
