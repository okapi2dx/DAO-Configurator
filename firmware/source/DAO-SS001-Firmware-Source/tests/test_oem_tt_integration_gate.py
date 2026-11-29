import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_oem_tt_integration_gate import audit, placement_qualified
from audit_overlay_ram_placement import direct_data_layout


class OemIntegrationGateTest(unittest.TestCase):
    def test_one_verified_placement_can_be_selected(self):
        placement = {
            "link_success": True,
            "state_irq_direct_overlaps": {"usb": []},
            "state_register_bank_1_overlap": [],
            "data_fits_direct_ram": True,
            "data_irq_direct_overlaps": {"usb": []},
            "data_register_bank_1_overlap": [],
            "data_idata_overlap": [],
            "idata_register_bank_1_overlap": [],
            "data_setup_overlap": [],
            "data_tt_overlap": [],
            "idata_setup_overlap": [],
            "idata_tt_overlap": [],
            "stack_and_indirect_access_verified": True,
        }
        self.assertTrue(placement_qualified(placement))
        placement["stack_and_indirect_access_verified"] = False
        self.assertFalse(placement_qualified(placement))
        self.assertFalse(placement_qualified({"link_success": False}))

    def test_whole_dseg_collision_blocks_placement_even_with_safe_state(self):
        entry = {
            "link_success": True,
            "state_irq_direct_overlaps": {"usb": []},
            "state_register_bank_1_overlap": [],
            "data_fits_direct_ram": True,
            "data_irq_direct_overlaps": {"usb": [0x36]},
            "data_register_bank_1_overlap": [],
            "data_idata_overlap": [],
            "idata_register_bank_1_overlap": [],
            "data_setup_overlap": [],
            "data_tt_overlap": [],
            "idata_setup_overlap": [],
            "idata_tt_overlap": [],
            "stack_and_indirect_access_verified": True,
        }
        self.assertFalse(placement_qualified(entry))
        entry["data_irq_direct_overlaps"]["usb"] = []
        self.assertTrue(placement_qualified(entry))
        entry["data_fits_direct_ram"] = False
        self.assertFalse(placement_qualified(entry))

    def test_direct_and_indirect_alias_or_irq_bank_blocks_placement(self):
        entry = {
            "link_success": True,
            "state_irq_direct_overlaps": {"usb": []},
            "state_register_bank_1_overlap": [],
            "data_fits_direct_ram": True,
            "data_irq_direct_overlaps": {"usb": []},
            "data_register_bank_1_overlap": [],
            "data_idata_overlap": [],
            "idata_register_bank_1_overlap": [],
            "data_setup_overlap": [],
            "data_tt_overlap": [],
            "idata_setup_overlap": [],
            "idata_tt_overlap": [],
            "stack_and_indirect_access_verified": True,
        }
        self.assertTrue(placement_qualified(entry))
        entry["data_idata_overlap"] = [0x60]
        self.assertFalse(placement_qualified(entry))
        entry["data_idata_overlap"] = []
        entry["idata_register_bank_1_overlap"] = [0x08]
        self.assertFalse(placement_qualified(entry))

    def test_direct_data_layout_covers_direct_and_overlay_temporaries(self):
        map_text = ("DSEG 00000000 00000045 = 69. bytes (REL,CON)\n"
                    "OSEG 00000079 00000003 = 3. bytes (REL,OVR)")
        layout = direct_data_layout(map_text, 0x40)
        self.assertEqual(layout["addresses"], set(range(0x40, 0x7C)))
        self.assertEqual(layout["data_size"], 0x3C)
        self.assertEqual(layout["data_end_exclusive"], 0x7C)
        self.assertTrue(layout["data_fits_direct_ram"])
        invalid = direct_data_layout(
            "DSEG 00000000 00000045 = 69. bytes\nOSEG 0000007F 00000003 = 3. bytes",
            0x70,
        )
        self.assertFalse(invalid["data_fits_direct_ram"])
        with self.assertRaisesRegex(ValueError, "DSEG missing"):
            direct_data_layout("ISEG 00000090 00000012 = 18. bytes", 0x20)
        with self.assertRaisesRegex(ValueError, "OSEG missing"):
            direct_data_layout("DSEG 00000000 00000045 = 69. bytes", 0x20)

    def test_stock_image_cannot_be_used_for_configurator_settings(self):
        result = audit()
        self.assertLessEqual(result["fixed_settings_partial_rom_bytes"], 661)
        self.assertEqual(result["fixed_settings_sample_count"], 13)
        self.assertEqual(result["fixed_settings_oem_passthrough_sample_count"], 13)
        self.assertTrue(result["fixed_settings_oem_passthrough_linked"])
        self.assertLessEqual(result["fixed_settings_oem_passthrough_partial_rom_bytes"], 661)
        self.assertFalse(result["fixed_settings_exhaustive_coverage"])
        self.assertFalse(result["fixed_settings_release_prerequisites"]["fixed_settings_rom_coverage_qualified"])
        self.assertFalse(result["fixed_settings_release_prerequisites"]["oem_motion_reuse_rom_budget_qualified"])
        self.assertEqual(result["full_io_descriptor_rom_overflow_bytes"], 1076)
        self.assertEqual(result["minimum_additional_rom_savings_after_motion_reuse_bytes"], 556)
        self.assertTrue(result["fixed_settings_release_prerequisites"]["partial_tt_rom_fits"])
        self.assertFalse(result["fixed_settings_release_prerequisites"]["oem_usb_i2c_reuse_hook_verified"])
        self.assertFalse(result["fixed_settings_release_prerequisites"]["stock_mode2_fifo_preservation_verified"])
        self.assertFalse(result["fixed_settings_release_prerequisites"]["full_fixed_rom_image_qualified"])
        self.assertFalse(result["ready_to_flash_fixed_tt"])
        self.assertTrue(result["stock_rom_pass"])
        self.assertEqual(result["stock_input_framing_bits"], 40)
        self.assertEqual(result["stock_tt_normal_fifo_bytes"], 5)
        self.assertEqual(result["stock_tt_mode2_fifo_bytes"], 49)
        self.assertEqual(result["stock_tt_normal_usb_routine"], "0x360E")
        self.assertEqual(result["stock_tt_mode2_usb_routine"], "0x227F")
        self.assertFalse(result["release_prerequisites"]["tt_mode2_output_preservation_verified"])
        self.assertFalse(result["feature_id_1_8byte_descriptor_ready"])
        self.assertTrue(result["unnumbered_feature_descriptor_offline_preview_valid"])
        self.assertTrue(result["unnumbered_feature_descriptor_transfer_verified_in_emulator"])
        self.assertEqual(result["paged_xram_with_feature_descriptor_bytes_over_oem_window"],
                         result["paged_xram_bytes_over_oem_window"] + 66)
        self.assertFalse(result["unnumbered_feature_ep0_dispatch_ready"])
        self.assertTrue(result["oem_i2c_historical_emulation_verified"])
        self.assertFalse(result["oem_i2c_physical_mapping_qualified"])
        self.assertFalse(result["stock_feature_set_get_ready"])
        self.assertFalse(result["storage_partition_ready"])
        self.assertFalse(result["release_prerequisites"]["two_slot_journal_partition_verified"])
        self.assertFalse(result["release_prerequisites"]["rev9650_settings_compatibility_verified"])
        self.assertEqual([slot["start"] for slot in result["proposed_journal_slots"]],
                         ["0x3F80", "0x3F88"])
        self.assertTrue(all(slot["nominal_updater_window_overlap"]
                            for slot in result["proposed_journal_slots"]))
        self.assertFalse(result["release_prerequisites"]["rom_ram_overlay_qualified"])
        self.assertFalse(result["full_tt_rom_and_ram_reuse_verified"])
        # The compact linked mock leaves stack space in isolation.
        self.assertFalse(result["linked_tt_runtime_motion_ep0_mock_internal_ram_exhausted"])
        self.assertGreaterEqual(result["linked_tt_runtime_motion_ep0_mock_stack_available_bytes"], 128)
        self.assertEqual(result["linked_mock_exceeds_unrecorded_bytes"], result["linked_mock_rom_bytes"] - 1962)
        self.assertGreater(result["linked_mock_xram_bytes"], 0)
        self.assertFalse(result["release_prerequisites"]["ep0_report_id_0_or_1_set_qualified"])
        self.assertFalse(result["release_prerequisites"]["ep0_receive_length_qualified"])
        self.assertFalse(result["release_prerequisites"]["ep0_feature_get_readback_qualified"])
        self.assertFalse(result["release_prerequisites"]["irq_ram_ownership_qualified"])
        self.assertEqual(result["overlay_ram_placement_candidates"], 40)
        self.assertEqual(result["overlay_ram_link_successes"], 20)
        self.assertEqual(result["overlay_ram_link_failures"], 20)
        self.assertEqual(result["overlay_ram_link_successes"] + result["overlay_ram_link_failures"],
                         result["overlay_ram_placement_candidates"])
        self.assertTrue(all("internal RAM" in reason for reason in
                            result["overlay_ram_link_failure_reasons"]))
        self.assertEqual(result["overlay_ram_collision_free_candidates"], 0)
        self.assertEqual(result["overlay_ram_least_explicit_irq_collisions"], 7)
        self.assertEqual(result["overlay_ram_least_explicit_irq_collision_layouts"], [
            {"data_start": "0x08", "idata_start": "0x52"},
            {"data_start": "0x08", "idata_start": "0x80"},
            {"data_start": "0x08", "idata_start": "0x90"},
            {"data_start": "0x08", "idata_start": "0xB0"},
        ])
        smallest = result["overlay_ram_least_explicit_irq_collision_details"]
        self.assertEqual(len(smallest), 4)
        self.assertTrue(all(layout["irq_address_overlaps"] == {
            "sensor_irq": ["0x17"],
            "external_0_irq": ["0x18", "0x19", "0x1A", "0x1B", "0x1C", "0x1D"],
        } for layout in smallest))
        self.assertTrue(all(layout["bank_1_overlap"] == [
            "0x08", "0x09", "0x0A", "0x0B", "0x0C", "0x0D", "0x0E", "0x0F"
        ] for layout in smallest))
        self.assertEqual(result["overlay_ram_collision_causes"], {
            "state_register_bank_1_overlap": 4,
            "data_register_bank_1_overlap": 4,
            "data_idata_overlap": 0,
            "data_setup_overlap": 16,
            "data_tt_overlap": 8,
            "idata_setup_overlap": 0,
            "idata_tt_overlap": 15,
        })
        self.assertFalse(result["overlay_ram_stack_and_indirect_access_verified"])
        self.assertFalse(result["release_prerequisites"]["overlay_ram_layout_collision_free"])
        self.assertEqual(result["paged_xram_candidate_bytes"], 58)
        self.assertLessEqual(result["paged_xram_bytes_over_oem_window"], 0)
        self.assertFalse(result["paged_xram_candidate_qualified"])
        self.assertFalse(result["release_prerequisites"]["paged_xdata_backing_and_p2_ownership_verified"])
        self.assertEqual(result["oem_p2_verified_bit_reads"], 47)
        pin_reads = result["oem_p2_verified_bit_reads_by_pin"]
        self.assertEqual(set(pin_reads), {f"P2.{pin}" for pin in range(8)})
        self.assertEqual({pin: len(sites) for pin, sites in pin_reads.items()}, {
            "P2.0": 4, "P2.1": 6, "P2.2": 4, "P2.3": 15,
            "P2.4": 6, "P2.5": 4, "P2.6": 4, "P2.7": 4,
        })
        self.assertEqual(sum(map(len, pin_reads.values())), 47)
        self.assertTrue(all(address.startswith("0x") for addresses in pin_reads.values()
                            for address in addresses))
        self.assertEqual(result["oem_p2_verified_writes"], 1)
        self.assertFalse(result["oem_p2_physical_pin_semantics_verified"])
        self.assertEqual(result["stock_output_receive_cases_checked"], 32)
        self.assertEqual(result["stock_eight_byte_output_underflow_cases"], 16)
        self.assertEqual(result["stock_mode_1_output_fifo_reads"], 20)
        self.assertEqual(result["stock_feature_get_f5_overlength_cases"], 18)
        self.assertEqual(result["usb_irq_explicit_ram_write_sites"], 25)
        self.assertEqual(len(result["usb_other_irq_shared_explicit_ram_addresses"]), 10)
        self.assertTrue(result["diagnostic_slot_updater_collision"])
        self.assertFalse(all(result["release_prerequisites"].values()))
        self.assertFalse(result["device_verification"]["power_cycle_settings_restore_verified"])
        self.assertFalse(result["device_verification"]["physical_usb_feature_verified"])
        self.assertFalse(result["ready_to_flash_configurable_tt"])
        self.assertFalse(result["ready_for_release"])


if __name__ == "__main__":
    unittest.main()
