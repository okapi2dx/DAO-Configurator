"""Guard against silently assuming the OEM joystick advertises TT Features."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from audit_oem_feature_compat import (
    inventory, parse_report_items, preview_unnumbered_feature,
)
from build_offline_overlay import OVERLAY_START
from oem_tt_descriptor import patch_descriptor
from rom_gate import STOCK, parse_hex


class OemHidFeatureTests(unittest.TestCase):
    def test_normal_stock_joystick_is_five_input_bytes_without_feature(self):
        report = inventory(parse_hex(STOCK))
        self.assertEqual(report["normal_mode_vid_pid"], "1CCF:8048")
        self.assertEqual(report["stock_gamepad_input_bits"], 40)
        self.assertTrue(report["stock_gamepad_input_payload_preserved"])
        self.assertFalse(report["stock_gamepad_feature_present"])
        self.assertFalse(report["stock_gamepad_report_id_one_eight_byte_feature"])
        self.assertEqual([row["descriptor_length"] for row in report["reports"]], [47, 50, 63])
        self.assertEqual(report["reports"][2]["layout_bits_by_report_id"]["output"]["0"], 8)

    def test_proposed_unnumbered_feature_preserves_stock_gamepad_input(self):
        result = inventory(parse_hex(STOCK))["unnumbered_feature_descriptor_preview"]
        self.assertEqual(result["candidate_descriptor_bytes"], 66)
        self.assertEqual(result["added_descriptor_bytes"], 16)
        self.assertEqual(result["proposed_feature_report_id"], 0)
        self.assertEqual(result["proposed_feature_payload_bytes"], 8)
        self.assertFalse(result["stock_ep0_feature_set_accepts_proposed_id"])
        self.assertTrue(result["requires_new_ep0_feature_set_dispatch"])
        self.assertTrue(result["oem_input_report_remains_five_unnumbered_bytes"])
        self.assertFalse(result["usb_hook_or_rom_placement_qualified"])
        layout = parse_report_items(bytes.fromhex(result["candidate_descriptor_hex"]))
        self.assertEqual(layout["input"], {"0": 40})
        self.assertEqual(layout["feature"], {"0": 64})

    def test_candidate_rejects_changes_to_expected_gamepad_layout(self):
        with self.assertRaises(ValueError):
            preview_unnumbered_feature(b"\x00" * 50)

    def test_descriptor_relocation_cannot_overwrite_linked_code(self):
        rom = parse_hex(STOCK)
        rom[OVERLAY_START + 65] = 0x22
        with self.assertRaisesRegex(ValueError, "overlaps linked ROM"):
            patch_descriptor(rom, OVERLAY_START)

    def test_potential_future_feature_descriptor_is_detected(self):
        # Vendor-defined Feature ID 1 with 8 * 8 bits, and a 5-byte input.
        report = bytes.fromhex(
            "06 00 ff 09 01 a1 01 85 01 75 08 95 08 b1 02 "
            "75 08 95 05 81 02 c0"
        )
        parsed = parse_report_items(report)
        self.assertEqual(parsed["feature"], {"1": 64})
        self.assertEqual(parsed["input"], {"1": 40})

    def test_rejects_truncated_items_and_unbalanced_state(self):
        for candidate in (b"\x95", b"\xfe\x04\x01\x05",
                          b"\xa1\x01", b"\xc0", b"\xb4", b"\x85\x00"):
            with self.subTest(candidate=candidate), self.assertRaises(ValueError):
                parse_report_items(candidate)

    def test_historic_sample_matching_is_not_live_attestation(self):
        from tempfile import TemporaryDirectory
        import json
        with TemporaryDirectory() as tmp:
            sample_file = Path(tmp) / "historic.json"
            sample_file.write_text(json.dumps({
                "identity": "VID_1CCF&PID_8048", "configuration_hex": "not stock",
            }), encoding="utf-8")
            result = inventory(parse_hex(STOCK), sample_file)
            self.assertFalse(result["historic_normal_mode_standard_configuration_matches_stock"])
            self.assertFalse(result["stock_usb_feature_set_get_qualified"])


if __name__ == "__main__":
    unittest.main()

