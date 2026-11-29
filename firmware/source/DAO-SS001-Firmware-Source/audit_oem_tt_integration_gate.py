"""Combined fail-closed readiness gate for installing the SS001 TT Feature hook.

The current OEM image cannot service the Configurator's eight-byte profile.
This gate ties descriptor, EP0, storage, and ROM facts to one check so a
future patch cannot be released based on the USB descriptor alone.
"""
import json

from audit_oem_feature_compat import inventory
from audit_oem_storage_reuse import audit as storage_audit
from audit_oem_boot_i2c_reuse import audit as boot_i2c_audit
from audit_linked_tt_rom import audit_link
from audit_full_tt_rom import measure as full_tt_measure
from audit_oem_ep0_routes import audit as ep0_routes_audit
from audit_oem_output_receive import audit as output_receive_audit
from audit_oem_iram_ownership import inspect as iram_ownership_audit
from audit_oem_tt_control_flow import inspect as tt_control_flow_audit
from audit_overlay_ram_placement import audit as overlay_ram_placement_audit
from audit_paged_memory import (measure as paged_memory_measure, measure_with_io,
                                measure_fixed_size_samples, measure_stock_motion_reuse_bound)
from audit_oem_p2_usage import inspect as p2_usage_audit
from oem_tt_descriptor import audit as descriptor_transfer_audit
from rom_gate import STOCK, audit as rom_audit, parse_hex


def placement_known_collision_free(entry):
    return (entry["link_success"]
            and not any(entry["state_irq_direct_overlaps"].values())
            and not entry["state_register_bank_1_overlap"]
            and entry["data_fits_direct_ram"]
            and not any(entry["data_irq_direct_overlaps"].values())
            and not entry["data_register_bank_1_overlap"]
            and not entry["data_idata_overlap"]
            and not entry["idata_register_bank_1_overlap"]
            and not entry["data_setup_overlap"]
            and not entry["data_tt_overlap"]
            and not entry["idata_setup_overlap"]
            and not entry["idata_tt_overlap"])


def placement_qualified(entry):
    return (placement_known_collision_free(entry)
            and entry["stack_and_indirect_access_verified"])


def audit():
    rom = rom_audit(STOCK)
    descriptor = inventory(parse_hex(STOCK))
    storage = storage_audit()
    boot_i2c = boot_i2c_audit()
    linked = audit_link()
    full_tt = full_tt_measure()
    ep0 = ep0_routes_audit()
    output_receive = output_receive_audit()
    iram = iram_ownership_audit()
    tt_control = tt_control_flow_audit()
    overlay_ram = overlay_ram_placement_audit()
    paged_memory = paged_memory_measure()
    paged_io = measure_with_io()
    fixed_tt = measure_fixed_size_samples()
    fixed_passthrough = measure_fixed_size_samples(with_oem_passthrough=True)
    motion_reuse = measure_stock_motion_reuse_bound()
    p2_usage = p2_usage_audit()
    descriptor_transfer = descriptor_transfer_audit()
    if not rom["pass"] or rom["changed_bytes"] != 0:
        raise ValueError("unexpected OEM ROM baseline")
    if descriptor["stock_gamepad_input_bits"] != 40:
        raise ValueError("unexpected OEM gamepad Input descriptor")
    # Reuse the stock accumulator and FIFO path.  The USB mode-2 path has
    # distinct framing, and must be accounted for before a live TT hook.
    if (tt_control["normal_fifo_packet"]["length"] != 5
            or tt_control["tt_transmit_candidate"]["source_iram"] != "0x8B"
            or tt_control["tt_transmit_candidate"]["routine"] != "0x360E"
            or tt_control["tt_transmit_candidate"]["write_movx_register"] != "0xFFDC"
            or tt_control["usb_report_mode_paths"]["iram_0x86_other_values"]["routine"] != "0x360E"
            or tt_control["usb_report_mode_paths"]["iram_0x86_other_values"]["length_register_0xFA"] != 5
            or tt_control["usb_report_mode_paths"]["iram_0x86_equals_2"]["routine"] != "0x227F"
            or tt_control["usb_report_mode_paths"]["iram_0x86_equals_2"]["length_register_0xFA"] != 0x31
            or tt_control["mode2_fifo_write_count"] != 0x31):
        raise ValueError("unexpected OEM TT output routing")
    if (ep0["set_report_id_0_or_1_accepted"] or output_receive["setup_length_filtered"]
            or output_receive["eight_byte_fifo_short_cases"] != 16
            or not output_receive["eight_byte_fifo_underflow_detected"]
            or not all(entry["setup_length_invariant"] for entry in
                       output_receive["eight_byte_fifo_short_behavior_by_mode"].values())):
        raise ValueError("unexpected OEM EP0 routing or receive behavior")
    if (not ep0["get_mode_1_f5_exceeds_requested_length"]
            or len(ep0["get_mode_1_f5_excess_fifo_cases"]) != 18):
        raise ValueError("unexpected OEM Feature GET length behavior")
    proposed = descriptor["unnumbered_feature_descriptor_preview"]
    if not (proposed["oem_input_report_remains_five_unnumbered_bytes"]
            and proposed["proposed_feature_report_id"] == 0
            and proposed["proposed_feature_payload_bytes"] == 8):
        raise ValueError("proposed Feature descriptor changes OEM Input framing")
    # A valid descriptor preview does not qualify the OEM receive path.
    # These must be independently verified before emitting a flash candidate.
    prerequisites = {
        "stock_rom_within_limit": rom["pass"],
        "normal_input_unchanged": descriptor["stock_gamepad_input_payload_preserved"],
        "feature_descriptor_installed": descriptor["stock_gamepad_feature_present"],
        "feature_set_get_verified": descriptor["stock_usb_feature_set_get_qualified"],
        "storage_partition_verified": storage["oem_storage_partition_qualified"],
        "two_slot_journal_partition_verified": storage["proposed_two_slot_journal_qualified"],
        "physical_i2c_mapping_verified": boot_i2c["physical_eeprom_mapping_qualified"],
        # REV9650 records have six settings and use a different checksum and
        # sequence width. A compatible migration has not been implemented.
        "rev9650_settings_compatibility_verified": False,
        "tt_control_bindings_verified": False,
        "tt_mode2_output_preservation_verified": False,
        "rom_ram_overlay_qualified": (linked["product_fits_in_oem_rom"]
                                      and linked["ram_collision_free_with_oem"]
                                      and linked["has_actual_oem_reuse_placement"]
                                      and full_tt["real_oem_rom_placement_verified"]
                                      and full_tt["real_oem_usb_i2c_irq_integrated"]
                                      and not full_tt["linked_full_mock_internal_ram_exhausted"]),
        "ep0_report_id_0_or_1_set_qualified": ep0["set_report_id_0_or_1_accepted"],
        "ep0_receive_length_qualified": output_receive["actual_receive_length_ready_irq_proven"],
        "ep0_feature_get_readback_qualified": (ep0["get_report_is_settings_readback"]
                                               and not ep0["get_mode_1_f5_exceeds_requested_length"]),
        "irq_ram_ownership_qualified": (iram["physical_memory_ownership_verified"]
                                        and iram["irq_stack_and_register_bank_abi_verified"]
                                        and iram["indirect_iram_and_xdata_access_resolved"]),
        "overlay_ram_layout_collision_free": any(
            placement_qualified(entry) for entry in overlay_ram["placements"]
        ),
        "paged_xdata_backing_and_p2_ownership_verified": (
            paged_memory["paged_memory_and_p2_qualified"]
            and p2_usage["paged_xdata_page_ownership_verified"]
            and p2_usage["physical_p2_pin_semantics_verified"]
        ),
    }
    device_verification = {
        "power_cycle_settings_restore_verified": False,
        "physical_usb_feature_verified": False,
    }
    fixed_prerequisites = {
        "partial_tt_rom_fits": fixed_tt["all_samples_fit_partial_link"],
        "fixed_settings_rom_coverage_qualified": fixed_tt["exhaustive_settings_coverage"],
        "oem_usb_i2c_reuse_hook_verified": fixed_tt["oem_usb_and_i2c_adapter_linked"],
        "tt_state_and_oem_motion_hook_verified": False,
        "stock_mode2_fifo_preservation_verified": False,
        "paged_ram_and_p2_verified": (paged_memory["paged_memory_and_p2_qualified"]
                                     and p2_usage["paged_xdata_page_ownership_verified"]
                                     and p2_usage["physical_p2_pin_semantics_verified"]),
        "irq_stack_and_register_bank_verified": iram["irq_stack_and_register_bank_abi_verified"],
        "full_fixed_rom_image_qualified": False,
        "oem_motion_reuse_rom_budget_qualified": (
            motion_reuse["remaining_excess_before_hooks_bytes"] <= 0
            and motion_reuse["oem_motion_hook_implemented"]),
        "physical_device_verified": False,
    }
    linked_layouts = [entry for entry in overlay_ram["placements"] if entry["link_success"]]
    irq_overlap_counts = [
        (sum(len(addresses) for addresses in entry["data_irq_direct_overlaps"].values()), entry)
        for entry in linked_layouts
    ]
    least_irq_overlaps = min((count for count, _ in irq_overlap_counts), default=None)
    least_irq_details = [
        {"data_start": f"0x{entry['data_start_option']:02X}",
         "idata_start": f"0x{entry['idata_start_option']:02X}",
         "irq_address_overlaps": {
             irq: [f"0x{address:02X}" for address in addresses]
             for irq, addresses in entry["data_irq_direct_overlaps"].items()
             if addresses
         },
         "bank_1_overlap": [f"0x{address:02X}" for address in entry["data_register_bank_1_overlap"]],
         "idata_tt_overlap": [f"0x{address:02X}" for address in entry["idata_tt_overlap"]]}
        for count, entry in irq_overlap_counts if count == least_irq_overlaps
    ]
    return {
        "stock_rom_pass": True,
        "stock_input_framing_bits": 40,
        "stock_tt_normal_fifo_bytes": tt_control["normal_fifo_packet"]["length"],
        "stock_tt_mode2_fifo_bytes": tt_control["mode2_fifo_write_count"],
        "stock_tt_normal_usb_routine": tt_control["tt_transmit_candidate"]["routine"],
        "stock_tt_mode2_usb_routine": tt_control["usb_report_mode_paths"]["iram_0x86_equals_2"]["routine"],
        "feature_id_1_8byte_descriptor_ready": descriptor["stock_gamepad_report_id_one_eight_byte_feature"],
        "unnumbered_feature_descriptor_offline_preview_valid": True,
        "unnumbered_feature_descriptor_transfer_verified_in_emulator":
            descriptor_transfer["ep0_descriptor_transfer_verified_in_emulator"],
        "paged_xram_with_feature_descriptor_bytes_over_oem_window":
            paged_memory["bytes_over_oem_window"] + descriptor_transfer["new_rom_bytes"],
        "usb_i2c_test_link_rom_bytes": paged_io["candidate_rom_bytes"],
        "usb_i2c_test_link_with_descriptor_bytes_over_oem_window":
            paged_io["combined_bytes_over_oem_window"],
        "unnumbered_feature_ep0_dispatch_ready": not proposed["requires_new_ep0_feature_set_dispatch"],
        "stock_feature_set_get_ready": descriptor["stock_usb_feature_set_get_qualified"],
        "oem_i2c_historical_emulation_verified": boot_i2c["oem_i2c_offline_model_verified"],
        "oem_i2c_physical_mapping_qualified": boot_i2c["physical_eeprom_mapping_qualified"],
        "storage_partition_ready": storage["oem_storage_partition_qualified"],
        "diagnostic_slot_updater_collision": storage["diagnostic_slot_overlaps_updater_window"],
        "proposed_journal_slots": storage["proposed_two_slot_journal"],
        "release_prerequisites": prerequisites,
        "linked_mock_rom_bytes": linked["linked_mock_rom_bytes_including_startup"],
        "linked_tt_runtime_motion_ep0_mock_rom_bytes": full_tt["linked_full_mock_rom_bytes"],
        "estimated_tt_core_without_mock_startup_or_harness_bytes":
            full_tt["estimated_core_without_mock_startup_or_harness_bytes"],
        "estimated_tt_core_margin_in_unrecorded_span_bytes":
            full_tt["estimated_core_margin_in_unrecorded_span_bytes"],
        "linked_tt_runtime_motion_ep0_mock_over_span_bytes": full_tt["illustrative_over_span_bytes"],
        "linked_tt_runtime_motion_ep0_mock_internal_ram_exhausted": full_tt["linked_full_mock_internal_ram_exhausted"],
        "linked_tt_runtime_motion_ep0_mock_stack_available_bytes": full_tt["linked_full_mock_stack_available_bytes"],
        "full_tt_rom_and_ram_reuse_verified": (full_tt["real_oem_rom_placement_verified"]
                                                and full_tt["real_oem_usb_i2c_irq_integrated"]
                                                and not full_tt["linked_full_mock_internal_ram_exhausted"]),
        "linked_mock_exceeds_unrecorded_bytes": linked["illustrative_over_unrecorded_bytes"],
        "linked_mock_xram_bytes": linked["linked_mock_xram_bytes"],
        "stock_ep0_setup_cases_checked": ep0["synthetic_cases_checked"],
        "stock_output_receive_cases_checked": output_receive["synthetic_cases"],
        "stock_eight_byte_output_underflow_cases": output_receive["eight_byte_fifo_short_cases"],
        "stock_mode_1_output_fifo_reads": output_receive["mode_1_reads_with_twenty_byte_fifo"],
        "stock_feature_get_f5_overlength_cases": len(ep0["get_mode_1_f5_excess_fifo_cases"]),
        "usb_irq_explicit_ram_write_sites": len(iram["usb_iram_explicit_write_addresses"]),
        "usb_other_irq_shared_explicit_ram_addresses": iram["usb_vs_other_irq_explicit_write_intersection"],
        "overlay_ram_placement_candidates": len(overlay_ram["placements"]),
        "overlay_ram_link_successes": sum(entry["link_success"] for entry in overlay_ram["placements"]),
        "overlay_ram_link_failures": sum(not entry["link_success"] for entry in overlay_ram["placements"]),
        "overlay_ram_link_failure_reasons": sorted({
            entry["link_error"] for entry in overlay_ram["placements"]
            if not entry["link_success"]
        }),
        "overlay_ram_collision_free_candidates": sum(
            placement_known_collision_free(entry)
            for entry in overlay_ram["placements"]
        ),
        "overlay_ram_least_explicit_irq_collisions": least_irq_overlaps,
        "overlay_ram_least_explicit_irq_collision_layouts": [
            {"data_start": f"0x{entry['data_start_option']:02X}",
             "idata_start": f"0x{entry['idata_start_option']:02X}"}
            for count, entry in irq_overlap_counts if count == least_irq_overlaps
        ],
        "overlay_ram_least_explicit_irq_collision_details": least_irq_details,
        "overlay_ram_collision_causes": {
            key: sum(bool(entry[key]) for entry in overlay_ram["placements"]
                     if entry["link_success"])
            for key in ("state_register_bank_1_overlap", "data_register_bank_1_overlap",
                        "data_idata_overlap", "data_setup_overlap", "data_tt_overlap",
                        "idata_setup_overlap", "idata_tt_overlap")
        },
        "overlay_ram_stack_and_indirect_access_verified": all(
            entry["stack_and_indirect_access_verified"] for entry in overlay_ram["placements"]
            if entry["link_success"]
        ),
        "paged_xram_candidate_bytes": paged_memory["paged_xram_bytes"],
        "paged_xram_candidate_rom_bytes": paged_memory["candidate_rom_bytes"],
        "paged_xram_bytes_over_oem_window": paged_memory["bytes_over_oem_window"],
        "paged_xram_candidate_qualified": paged_memory["paged_memory_and_p2_qualified"],
        "oem_p2_verified_bit_reads": p2_usage["verified_p2_bit_reads"],
        "oem_p2_verified_bit_reads_by_pin": p2_usage["verified_p2_bit_reads_by_pin"],
        "oem_p2_verified_writes": p2_usage["verified_p2_writes"],
        "oem_p2_physical_pin_semantics_verified": p2_usage["physical_p2_pin_semantics_verified"],
        "device_verification": device_verification,
        "fixed_settings_partial_rom_bytes": fixed_tt["largest_sample_rom_bytes"],
        "fixed_settings_oem_passthrough_partial_rom_bytes": fixed_passthrough["largest_sample_rom_bytes"],
        "fixed_settings_oem_passthrough_sample_count": len(fixed_passthrough["samples"]),
        "fixed_settings_oem_passthrough_linked": fixed_passthrough["fixed_oem_ep0_passthrough_linked"],
        "fixed_settings_sample_count": len(fixed_tt["samples"]),
        "fixed_settings_exhaustive_coverage": fixed_tt["exhaustive_settings_coverage"],
        "full_io_descriptor_rom_overflow_bytes": paged_io["combined_bytes_over_oem_window"],
        "minimum_additional_rom_savings_after_motion_reuse_bytes":
            motion_reuse["minimum_additional_savings_before_hooks_bytes"],
        "fixed_settings_release_prerequisites": fixed_prerequisites,
        "ready_to_flash_fixed_tt": all(fixed_prerequisites.values()),
        "ready_to_flash_configurable_tt": all(prerequisites.values()),
        "ready_for_release": all(prerequisites.values()) and all(device_verification.values()),
        "blocking_requirements": [
            "Feature descriptor preserving normal Input framing",
            "Configurator-selected Feature ID must match the final OEM EP0 dispatch (0 or 1)",
            "EP0 eight-byte SET/GET, IRQ/FIFO/length handling",
            "Feature GET readback with exact response length (stock F5 route overlength)",
            "qualified persistent storage partition and boot restore",
            "REV9650 six-setting record compatibility and migration",
            "TT processing bindings and ROM/RAM impact audit",
            "Preserve both stock TT FIFO output modes during hook installation",
            "USB/sensor/other IRQ RAM ownership including indirect access and register banks",
            "Actual OEM overlay ROM placement and RAM collision analysis",
            "physical USB and power-cycle verification",
        ],
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
