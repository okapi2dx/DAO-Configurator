"""Integrity and capability checks for the offline OEM profile experiments."""

import json
import tempfile
import unittest
from pathlib import Path
import sys
import subprocess
import shutil
from unittest.mock import patch

from build_oem_tt_profile import ROOT, PROFILES, STOCK_HASH, profile_patch_addresses, build, digest, stock_usb_paths_preserved
from verify_oem_integration import load_hex


class OfflineProfileTests(unittest.TestCase):
    def test_bulk_publish_fails_closed_on_oem_path_guard(self):
        from build_all_fixed_profiles import build_all

        with tempfile.TemporaryDirectory() as directory:
            published = Path(directory)
            existing = published / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            existing.write_bytes(b"existing-hex")
            with patch("build_all_fixed_profiles.stock_tt_isr_paths_preserved", return_value=False):
                with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                    build_all(published)
            self.assertEqual(existing.read_bytes(), b"existing-hex")
            self.assertEqual(list(published.iterdir()), [existing])

    def test_published_preflight_fails_closed_on_oem_path_guard(self):
        from verify_published_profiles import verify

        name = "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
        with patch("verify_published_profiles.stock_i2c_update_entry_preserved", return_value=False):
            with self.assertRaisesRegex(ValueError, "published profile differs"):
                verify(ROOT / "build", name)

    def test_stock_tt_interrupt_paths_preserved_by_fixed_profiles(self):
        from build_oem_tt_profile import fixed_axis_image, stock_tt_isr_paths_preserved

        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        for mode, reverse, gain in PROFILES:
            self.assertTrue(stock_tt_isr_paths_preserved(
                stock, fixed_axis_image(stock, mode, reverse, gain)))
        for address in (0x19A8, 0x1A32, 0x1AB2):
            altered = dict(stock)
            altered[address] ^= 1
            self.assertFalse(stock_tt_isr_paths_preserved(stock, altered))

    def test_timer_guard_allows_only_mode_specific_release_patch(self):
        from build_oem_tt_profile import fixed_axis_image, stock_tt_timer_paths_preserved

        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        for mode, reverse, gain in PROFILES:
            candidate = fixed_axis_image(stock, mode, reverse, gain)
            self.assertTrue(stock_tt_timer_paths_preserved(stock, candidate, mode))
            for address in (0x2C82, 0x2CB1, 0x2CE8, 0x2CEF, 0x2D01):
                changed = dict(candidate)
                changed[address] ^= 1
                self.assertFalse(stock_tt_timer_paths_preserved(stock, changed, mode))
        self.assertFalse(stock_tt_timer_paths_preserved(stock, stock, "digital"))

    def test_fixed_digital_hold_ticks_builds_without_rom_growth(self):
        from build_oem_tt_profile import stock_tt_timer_paths_preserved

        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "custom.hex"
            for reverse in (False, True):
                for ticks in (0, 1, 10, 30, 255):
                    with self.subTest(reverse=reverse, ticks=ticks):
                        report = build("digital", reverse, 1, None, None, destination, hold_ticks=ticks)
                        candidate = load_hex(destination)
                        self.assertEqual(candidate[0x2CB1], ticks)
                        self.assertEqual(candidate.keys(), stock.keys())
                        self.assertEqual(report["additional_recorded_bytes"], 0)
                        self.assertEqual(report["profile"]["hold_ticks"], ticks)
                        self.assertEqual(report["profile"]["hold_ms"], "unqualified")
                        self.assertTrue(stock_tt_timer_paths_preserved(stock, candidate, "digital", ticks))
                        self.assertFalse(report["flash_ready"])
            for mode, ticks in (("analog", 10), ("digital", -1), ("digital", 256), ("digital", True)):
                with self.assertRaisesRegex(ValueError, "hold-ticks requires"):
                    build(mode, False, 1, None, None, destination, hold_ticks=ticks)
            reserved = Path(directory) / "SS001_FIXED_DIGITAL_NORMAL_1X_OFFLINE.hex"
            with self.assertRaisesRegex(ValueError, "separate output filename"):
                build("digital", False, 1, None, None, reserved, hold_ticks=30)
            self.assertFalse(reserved.exists())

    def test_fixed_reversal_pulses_guard(self):
        from build_oem_tt_profile import stock_tt_isr_paths_preserved, REVERSAL_THRESHOLD_ADDRESSES
        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "custom.hex"
            report = build("digital", True, 1, None, None, destination,
                           hold_ticks=30, reversal_pulses=254)
            candidate = load_hex(destination)
            self.assertEqual(candidate.keys(), stock.keys())
            self.assertEqual(report["additional_recorded_bytes"], 0)
            self.assertTrue(stock_tt_isr_paths_preserved(stock, candidate, 254))
            self.assertFalse(stock_tt_isr_paths_preserved(stock, candidate))
            for address in (*REVERSAL_THRESHOLD_ADDRESSES, 0x19FB, 0x1A9A, 0x19F8, 0x1A9F):
                altered = dict(candidate)
                altered[address] ^= 1
                self.assertFalse(stock_tt_isr_paths_preserved(stock, altered, 254))
            for invalid in (0, 255, 256, -1, True):
                with self.assertRaisesRegex(ValueError, "reversal-pulses requires"):
                    build("analog", False, 1, None, None, destination, reversal_pulses=invalid)
            reserved = Path(directory) / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            with self.assertRaisesRegex(ValueError, "separate output filename"):
                build("analog", False, 1, None, None, reserved, reversal_pulses=2)
            self.assertFalse(reserved.exists())
            self.assertFalse(report["flash_ready"])

    def test_stock_i2c_update_entry_preserved_by_fixed_profiles(self):
        from build_oem_tt_profile import fixed_axis_image, stock_i2c_update_entry_preserved

        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        for mode, reverse, gain in PROFILES:
            self.assertTrue(stock_i2c_update_entry_preserved(
                stock, fixed_axis_image(stock, mode, reverse, gain)))
        changed = dict(stock)
        changed[0x251A] ^= 1
        self.assertFalse(stock_i2c_update_entry_preserved(stock, changed))

    def test_stock_usb_fifo_paths_preserved_by_fixed_axis_profiles(self):
        from build_oem_tt_profile import fixed_axis_image

        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        for mode, reverse, gain in PROFILES:
            candidate = fixed_axis_image(stock, mode, reverse, gain)
            self.assertTrue(stock_usb_paths_preserved(stock, candidate))
        for address in (0x22F5, 0x325C, 0x360E):
            changed = dict(stock)
            changed[address] ^= 1
            self.assertFalse(stock_usb_paths_preserved(stock, changed))

    def test_direct_builder_restores_existing_pair_after_second_replace(self):
        from build_oem_tt_profile import publish_profile

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "profile.hex"
            sidecar = target.with_suffix(".json")
            target.write_bytes(b"old-hex")
            sidecar.write_bytes(b"old-json")
            original_replace = __import__("os").replace
            calls = 0

            def fail_after_sidecar_replace(source, destination):
                nonlocal calls
                calls += 1
                result = original_replace(source, destination)
                if calls == 2:
                    raise OSError("simulated error after sidecar replacement")
                return result

            with patch("build_oem_tt_profile.os.replace", side_effect=fail_after_sidecar_replace):
                with self.assertRaisesRegex(OSError, "error after sidecar replacement"):
                    publish_profile(target, b"new-hex", {"flash_ready": False})
            self.assertEqual(target.read_bytes(), b"old-hex")
            self.assertEqual(sidecar.read_bytes(), b"old-json")

    def test_builder_rejects_wrong_settings_for_audited_profile_name(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            with self.assertRaisesRegex(ValueError, "filename conflicts"):
                build("analog", True, 1, None, None, target)
            self.assertFalse(target.exists())
            self.assertFalse(target.with_suffix(".json").exists())
            report = build("analog", False, 1, None, None, target)
            self.assertEqual(report["profile"]["reverse"], False)

    def test_direct_builder_rejects_output_without_hex_extension(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "profile.json"
            with self.assertRaisesRegex(ValueError, "\.hex extension"):
                build("analog", False, 1, None, None, target)
            self.assertFalse(target.exists())

    def test_direct_builder_cleans_new_pair_when_sidecar_replace_fails(self):
        from build_oem_tt_profile import publish_profile

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "profile.hex"
            original_replace = __import__("os").replace
            calls = 0

            def fail_after_second_replace(source, destination):
                nonlocal calls
                calls += 1
                result = original_replace(source, destination)
                if calls == 2:
                    raise OSError("simulated post-replace failure")
                return result

            with patch("build_oem_tt_profile.os.replace", side_effect=fail_after_second_replace):
                with self.assertRaisesRegex(OSError, "simulated post-replace failure"):
                    publish_profile(target, b"new-hex", {"flash_ready": False})
            self.assertFalse(target.exists())
            self.assertFalse(target.with_suffix(".json").exists())

    def test_direct_builder_restores_pair_when_sidecar_replace_fails(self):
        from build_oem_tt_profile import publish_profile

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "profile.hex"
            sidecar = target.with_suffix(".json")
            target.write_bytes(b"original-hex")
            sidecar.write_bytes(b"original-json")
            from build_oem_tt_profile import os as builder_os
            original_replace = builder_os.replace
            calls = 0

            def fail_second_replace(source, destination):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError("simulated sidecar publish failure")
                return original_replace(source, destination)

            with patch("build_oem_tt_profile.os.replace", side_effect=fail_second_replace):
                with self.assertRaisesRegex(OSError, "simulated sidecar publish failure"):
                    publish_profile(target, b"new-hex", {"flash_ready": False})
            self.assertEqual(target.read_bytes(), b"original-hex")
            self.assertEqual(sidecar.read_bytes(), b"original-json")

    def test_direct_builder_rejects_oem_image_outside_updater_window(self):
        original_loader = load_hex

        def inject_out_of_range(path):
            image = original_loader(path)
            if Path(path).name == "SS001_v1.23_stock.hex":
                image[0x4000] = 0xFF
            return image

        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "profile.hex"
            with patch("build_oem_tt_profile.load_hex", side_effect=inject_out_of_range):
                with self.assertRaisesRegex(ValueError, "16KiB updater transfer window"):
                    build("analog", False, 1, None, None, target)
            self.assertFalse(target.exists())

    def test_single_profile_preflight_and_invalid_names(self):
        from verify_published_profiles import verify

        name = "SS001_FIXED_DIGITAL_REVERSE_1X_OFFLINE.hex"
        checked = verify(ROOT / "build", name)
        self.assertEqual([entry["profile"] for entry in checked], [name])
        for invalid in ("other.hex", "../SS001_v1.23_stock.hex", "SS001_v1.23_stock.hex"):
            with self.subTest(invalid=invalid):
                with self.assertRaisesRegex(ValueError, "unknown audited profile"):
                    verify(ROOT / "build", invalid)

    def test_updater_transfer_boundary_rejects_out_of_range_stock(self):
        from build_all_fixed_profiles import build_all
        from verify_published_profiles import verify

        source_loader = load_hex

        def inject_out_of_range_address(path):
            image = source_loader(path)
            if Path(path).name == "SS001_v1.23_stock.hex":
                image[0x4000] = 0xFF
            return image

        with tempfile.TemporaryDirectory() as directory:
            with patch("build_all_fixed_profiles.load_hex", side_effect=inject_out_of_range_address):
                with self.assertRaisesRegex(ValueError, "16KiB updater transfer window"):
                    build_all(Path(directory))
            with patch("verify_published_profiles.load_hex", side_effect=inject_out_of_range_address):
                with self.assertRaisesRegex(ValueError, "16KiB updater transfer window"):
                    verify(ROOT / "build")

    def test_bulk_publish_rejects_reordered_oem_records(self):
        from build_all_fixed_profiles import build_all

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            existing = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            existing.write_bytes(b"previous-hex")
            original_build = build

            def reorder_records(*args):
                report = original_build(*args)
                staged = args[-1]
                records = staged.read_bytes().splitlines(keepends=True)
                records[0], records[1] = records[1], records[0]
                changed_bytes = b"".join(records)
                staged.write_bytes(changed_bytes)
                report["sha256"] = digest(changed_bytes)
                staged.with_suffix(".json").write_text(json.dumps(report), encoding="utf-8")
                return report

            with patch("build_all_fixed_profiles.build", side_effect=reorder_records):
                with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                    build_all(destination)
            self.assertEqual(existing.read_bytes(), b"previous-hex")

    def test_bulk_publish_rejects_out_of_scope_rom_change(self):
        from build_all_fixed_profiles import build_all
        from build_oem_tt_profile import updater_records

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            existing = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            existing.write_bytes(b"previous-hex")
            original_build = build

            def inject_unapproved_change(*args):
                report = original_build(*args)
                staged = args[-1]
                stock_bytes = (ROOT / "SS001_v1.23_stock.hex").read_bytes()
                patched = load_hex(staged)
                patched[0x100] ^= 1
                changed_bytes = updater_records(stock_bytes, patched)
                staged.write_bytes(changed_bytes)
                report["sha256"] = digest(changed_bytes)
                staged.with_suffix(".json").write_text(json.dumps(report), encoding="utf-8")
                return report

            with patch("build_all_fixed_profiles.build", side_effect=inject_unapproved_change):
                with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                    build_all(destination)
            self.assertEqual(existing.read_bytes(), b"previous-hex")

    def test_preflight_rejects_consistent_but_wrong_profile_pair(self):
        from build_all_fixed_profiles import build_all
        from verify_published_profiles import verify

        with tempfile.TemporaryDirectory() as directory:
            published = Path(directory)
            build_all(published)
            correct = published / "SS001_FIXED_ANALOG_REVERSE_4X_OFFLINE.hex"
            wrong = published / "SS001_FIXED_ANALOG_NORMAL_4X_OFFLINE.hex"
            correct.write_bytes(wrong.read_bytes())
            correct.with_suffix(".json").write_bytes(wrong.with_suffix(".json").read_bytes())
            with self.assertRaisesRegex(ValueError, "differs from audited OEM patch"):
                verify(published)

    def test_read_only_preflight_rejects_tampered_sidecar(self):
        from build_all_fixed_profiles import build_all
        from verify_published_profiles import verify

        with tempfile.TemporaryDirectory() as directory:
            published = Path(directory)
            build_all(published)
            target = published / "SS001_FIXED_DIGITAL_REVERSE_1X_OFFLINE.json"
            report = json.loads(target.read_text(encoding="utf-8"))
            report["flash_ready"] = True
            target.write_text(json.dumps(report), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from audited OEM patch"):
                verify(published)

    def test_read_only_preflight_rejects_tampered_published_hex(self):
        from build_all_fixed_profiles import build_all
        from verify_published_profiles import verify

        with tempfile.TemporaryDirectory() as directory:
            published = Path(directory)
            build_all(published)
            self.assertEqual(len(verify(published)), len(PROFILES))
            target = published / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            contents = target.read_bytes()
            target.write_bytes(contents.replace(b":", b";", 1))
            with self.assertRaisesRegex(ValueError, "fingerprint mismatch"):
                verify(published)

    def test_bulk_publish_error_after_replace_restores_attempted_target(self):
        from build_all_fixed_profiles import build_all, publish_bytes

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            original_hex = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            original_json = original_hex.with_suffix(".json")
            original_hex.write_bytes(b"old-hex")
            original_json.write_bytes(b"old-json")
            calls = 0

            def fail_after_second_replace(target, content):
                nonlocal calls
                calls += 1
                publish_bytes(target, content)
                if calls == 2:
                    raise OSError("simulated error after replacement")

            with patch("build_all_fixed_profiles.publish_bytes", side_effect=fail_after_second_replace):
                with self.assertRaisesRegex(OSError, "error after replacement"):
                    build_all(destination)
            self.assertEqual(original_hex.read_bytes(), b"old-hex")
            self.assertEqual(original_json.read_bytes(), b"old-json")

    def test_bulk_publish_failure_rolls_back_hex_and_json(self):
        from build_all_fixed_profiles import build_all, publish_bytes

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            original_hex = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            original_json = original_hex.with_suffix(".json")
            original_hex.write_bytes(b"old-hex")
            original_json.write_bytes(b"old-json")
            calls = 0

            def fail_on_third_publish(target, content):
                nonlocal calls
                calls += 1
                if calls == 3:
                    raise OSError("simulated third-file publish failure")
                publish_bytes(target, content)

            with patch("build_all_fixed_profiles.publish_bytes", side_effect=fail_on_third_publish):
                with self.assertRaisesRegex(OSError, "third-file publish failure"):
                    build_all(destination)
            self.assertEqual(original_hex.read_bytes(), b"old-hex")
            self.assertEqual(original_json.read_bytes(), b"old-json")
            self.assertEqual(sorted(path.name for path in destination.iterdir()),
                             sorted((original_hex.name, original_json.name)))

    def test_bulk_build_rejects_tampered_staged_sidecar_before_publishing(self):
        from build_all_fixed_profiles import build_all

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            existing = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            existing.write_bytes(b"previous-hex")
            existing.with_suffix(".json").write_bytes(b"previous-json")
            original_build = build
            calls = 0

            def corrupt_last_sidecar(*args):
                nonlocal calls
                report = original_build(*args)
                calls += 1
                if calls == len(PROFILES):
                    sidecar = args[-1].with_suffix(".json")
                    data = json.loads(sidecar.read_text(encoding="utf-8"))
                    data["sha256"] = "invalid"
                    sidecar.write_text(json.dumps(data), encoding="utf-8")
                return report

            with patch("build_all_fixed_profiles.build", side_effect=corrupt_last_sidecar):
                with self.assertRaisesRegex(ValueError, "integrity mismatch"):
                    build_all(destination)
            self.assertEqual(calls, len(PROFILES))
            self.assertEqual(existing.read_bytes(), b"previous-hex")
            self.assertEqual(existing.with_suffix(".json").read_bytes(), b"previous-json")

    def test_bulk_build_rejects_rom_growth_before_publishing(self):
        from build_all_fixed_profiles import build_all

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            sentinel = destination / "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            sentinel.write_bytes(b"previous-version")
            with patch("build_all_fixed_profiles.build") as fake_build:
                fake_build.return_value = {
                    "additional_recorded_bytes": 1,
                    "sha256": "invalid",
                    "flash_ready": False,
                }
                with self.assertRaisesRegex(ValueError, "unexpected ROM growth"):
                    build_all(destination)
            self.assertEqual(sentinel.read_bytes(), b"previous-version")

    def test_bulk_build_late_failure_preserves_existing_profiles(self):
        from build_all_fixed_profiles import build_all

        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory)
            first_name = "SS001_FIXED_ANALOG_NORMAL_1X_OFFLINE.hex"
            first = destination / first_name
            first.write_bytes(b"previous-hex")
            first.with_suffix(".json").write_text("previous-json", encoding="utf-8")
            original_build = build
            calls = 0

            def fail_on_last_profile(*args):
                nonlocal calls
                calls += 1
                if calls == len(PROFILES):
                    raise ValueError("simulated late build failure")
                return original_build(*args)

            with patch("build_all_fixed_profiles.build", side_effect=fail_on_last_profile):
                with self.assertRaisesRegex(ValueError, "late build failure"):
                    build_all(destination)
            self.assertEqual(calls, len(PROFILES))
            self.assertEqual(first.read_bytes(), b"previous-hex")
            self.assertEqual(first.with_suffix(".json").read_text(encoding="utf-8"), "previous-json")

    def test_published_fixed_hex_matches_rebuilt_profiles(self):
        """Catch stale updater files after changes to the fixed-profile generator."""
        with tempfile.TemporaryDirectory() as directory:
            for mode, reverse, gain in PROFILES:
                name = f"SS001_FIXED_{mode.upper()}_{'REVERSE' if reverse else 'NORMAL'}_{gain}X_OFFLINE.hex"
                published = ROOT / "build" / name
                with self.subTest(profile=name):
                    self.assertTrue(published.is_file(), f"missing generated profile {name}")
                    rebuilt = Path(directory) / name
                    report = build(mode, reverse, gain, None, None, rebuilt)
                    self.assertEqual(published.read_bytes(), rebuilt.read_bytes())
                    published_report = json.loads(published.with_suffix(".json").read_text(encoding="utf-8"))
                    self.assertEqual(published_report["sha256"], digest(published.read_bytes()))
                    self.assertEqual(published_report["profile"], report["profile"])
                    self.assertEqual(published_report["changed_stock_ranges"], report["changed_stock_ranges"])
                    self.assertFalse(published_report["flash_ready"])
                    self.assertEqual(report["additional_recorded_bytes"], 0)
                    self.assertEqual(report["updater_hex_file_bytes"],
                                     (ROOT / "SS001_v1.23_stock.hex").stat().st_size)

    def test_all_audited_profiles_reproduce_expected_bytes(self):
        counts = {
            ("analog", 1): (0, 2),
            ("analog", 2): (20, 22),
            ("analog", 3): (38, 40),
            ("analog", 4): (36, 38),
            **{("analog", gain): (40, 40) for gain in range(5, 11)},
            ("digital", 1): (11, 13),
        }
        stock = load_hex(ROOT / "SS001_v1.23_stock.hex")
        stock_blob = (ROOT / "SS001_v1.23_stock.hex").read_bytes()
        with tempfile.TemporaryDirectory() as directory:
            for mode, reverse, gain in PROFILES:
                with self.subTest(mode=mode, reverse=reverse, gain=gain):
                    changed = counts[mode, gain][reverse]
                    destination = Path(directory) / "profile.hex"
                    report = build(mode, reverse, gain, None, None, destination)
                    self.assertEqual(report["stock_sha256"], STOCK_HASH)
                    self.assertEqual(digest(destination.read_bytes()), report["sha256"])
                    self.assertEqual(report["stock_recorded_bytes"], 14240)
                    self.assertEqual(report["candidate_recorded_bytes"], 14240)
                    self.assertEqual(report["application_rom_limit_bytes"], 0x3F40)
                    self.assertEqual(report["updater_transfer_window_bytes"], 0x4000)
                    self.assertEqual(report["stock_application_recorded_bytes"], 14230)
                    self.assertEqual(report["candidate_application_recorded_bytes"], 14230)
                    self.assertEqual(report["stock_updater_trailer_recorded_bytes"], 10)
                    self.assertEqual(report["candidate_updater_trailer_recorded_bytes"], 10)
                    self.assertEqual(sum(row["bytes"] for row in report["changed_stock_ranges"]), changed)
                    self.assertEqual(report["added_ranges"], [])
                    self.assertEqual(load_hex(destination).keys(), stock.keys())
                    changed_addresses = {address for address, value in load_hex(destination).items()
                                         if stock[address] != value}
                    self.assertTrue(changed_addresses <= profile_patch_addresses(mode))
                    candidate_blob = destination.read_bytes()
                    if not changed:
                        self.assertEqual(candidate_blob, stock_blob)
                    self.assertEqual(len(candidate_blob), len(stock_blob))
                    for old_line, new_line in zip(stock_blob.splitlines(keepends=True),
                                                  candidate_blob.splitlines(keepends=True)):
                        self.assertEqual(new_line[:9], old_line[:9])
                        self.assertEqual(new_line[len(new_line.rstrip(b"\r\n")):],
                                         old_line[len(old_line.rstrip(b"\r\n")):])
                    lines = destination.read_text(encoding="ascii").splitlines()
                    self.assertTrue(all(bytes.fromhex(line[1:])[3] == 0 for line in lines[:-1]))
                    self.assertEqual(lines[-1], ":00000001FF")
                    self.assertEqual(report["omitted_stock_bytes"], 0)
                    self.assertEqual(report["profile"]["deadzone"], "OEM unchanged")
                    self.assertEqual(report["profile"]["hold_ms"], "OEM unchanged")
                    self.assertFalse(report["flash_ready"])

    def test_rejects_unimplemented_settings_even_when_zero(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / "unsupported.hex"
            for deadzone, hold in ((0, None), (None, 0), (10, 20)):
                with self.subTest(deadzone=deadzone, hold=hold):
                    with self.assertRaisesRegex(ValueError, "not implemented"):
                        build("analog", False, 1, deadzone, hold, destination)
                    self.assertFalse(destination.exists())

    def test_rejects_unverified_combinations(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaisesRegex(ValueError, "no audited OEM runtime"):
                build("digital", True, 2, None, None, Path(directory) / "profile.hex")

    def test_rejects_oem_source_as_output(self):
        with self.assertRaisesRegex(ValueError, "replace the OEM source"):
            build("analog", True, 1, None, None, ROOT / "SS001_v1.23_stock.hex")

    def test_fixed_profiles_on_8051_and_updater(self):
        project = Path.home() / "Documents/Codex/2026-11-04/ss001-v1-23"
        source = project / "restart-from-stock-20261122"
        emulator = project / "work/emu8051"
        if not source.exists() or not shutil.which("gcc"):
            self.skipTest("8051 emulator source and GCC are required")
        sys.path.insert(0, str(source))
        sys.path.insert(0, str(source / "tests"))
        from test_updater_parser_cpu import EXE, LoopMachine, execute_records

        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            runner = folder / "runner.exe"
            boot_runner = folder / "boot.exe"
            live_bank_runner = folder / "live_bank.exe"
            work = project / "work"
            for fixtures, executable in (
                ((source / "tests/verify_fixed_reverse_cpu.c",), runner),
                ((work / "verify_stock_serial_image_map.c",), boot_runner),
                ((work / "qa-af-write-bridge/boot_verify.c", work / "stock_boot_live_bank.c"),
                 live_bank_runner),
            ):
                subprocess.run(["gcc", "-O2", "-I" + str(emulator), "-I" + str(work),
                                *(str(fixture) for fixture in fixtures),
                                *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                                "-o", str(executable)], check=True, capture_output=True)

            def image_bytes(image, length):
                result = bytearray([255]) * length
                for address, value in image.items():
                    result[address] = value
                return bytes(result)

            stock = folder / "stock.bin"
            stock_image = image_bytes(load_hex(ROOT / "SS001_v1.23_stock.hex"), 65536)
            stock.write_bytes(stock_image)
            serial_input = folder / "serial.bin"
            mapped_image = folder / "mapped.bin"
            coverage_file = folder / "coverage.bin"

            def boot_from_serial(data):
                serial_input.write_bytes(data)
                result = subprocess.run([str(boot_runner), str(stock), str(serial_input), "165",
                                         str(mapped_image), str(coverage_file), "caller"],
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                evidence = json.loads(result.stdout)
                self.assertEqual(evidence["caller_lcall_executed"], 1)
                self.assertEqual(evidence["transmit_prefix"], [0xA0, 0, 0, 0xA1])
                return evidence, mapped_image.read_bytes()

            for mode, reverse, gain in PROFILES:
                with self.subTest(mode=mode, reverse=reverse, gain=gain):
                    profile = folder / "profile.hex"
                    build(mode, reverse, gain, None, None, profile)
                    image = load_hex(profile)
                    records = profile.read_text(encoding="ascii").splitlines()
                    actual = execute_records([line[1:] for line in records[:-1]], bytes([255]) * 0x4000)
                    self.assertEqual(actual, image_bytes(image, 0x4000))
                    machine = LoopMachine(EXE.read_bytes(), actual)
                    result = machine.run(counter=0, enabled=0, erase=0, token_failures=1)
                    self.assertEqual(bytes(machine.transmitted), actual)
                    self.assertEqual(result["successful_data_blocks"], 2048)
                    counter = 0x12345678
                    machine = LoopMachine(EXE.read_bytes(), actual)
                    result = machine.run(counter=counter, enabled=1, erase=0, token_failures=1)
                    self.assertEqual(result["successful_data_blocks"], 2048)
                    transmitted = bytes(machine.transmitted)
                    self.assertEqual(transmitted, actual[:0x3FF0] + b"\x78\x56\x34" + actual[0x3FF3:])

                    # Connect the actual emulated updater output to the stock
                    # serial startup model, then execute the mapped TT code.
                    evidence, mapped = boot_from_serial(transmitted)
                    self.assertEqual(evidence["fallback_entries"], 0)
                    self.assertEqual(evidence["serial_reads"], 0x3FFB)
                    self.assertEqual(mapped, actual[:0x3FFB] + b"\xa5" * 5)
                    binary = folder / "profile.bin"
                    binary.write_bytes(mapped + b"\xff" * (65536 - len(mapped)))
                    result = subprocess.run([str(runner), str(stock), str(binary), str(gain),
                                             str(int(reverse)), str(int(mode == "digital"))],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

                    # Exercise the actual OEM reset and I2C GPIO instructions
                    # for every fixed profile with a virtual EEPROM. Cover both
                    # write-tag branches and three initial RAM conditions.
                    binary.write_bytes(transmitted.ljust(65536, b"\xff"))
                    result = subprocess.run([str(live_bank_runner), str(stock), str(binary)],
                                            capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    self.assertEqual(result.stdout.count("LIVE_BANK tag_before="), 6)

            invalid = bytearray(transmitted)
            invalid[0x3FF4] ^= 1
            evidence, mapped = boot_from_serial(invalid)
            self.assertEqual(evidence["fallback_entries"], 1)
            self.assertEqual(mapped, stock_image[:0x4000])

    def test_oem_updater_failure_paths_on_fixed_images(self):
        """Verify OEM retry, erase, cancellation and counter-wrap paths offline."""
        project = Path.home() / "Documents/Codex/2026-11-04/ss001-v1-23"
        source = project / "restart-from-stock-20261122"
        if not source.exists():
            self.skipTest("OEM updater emulator is unavailable")
        sys.path.insert(0, str(source))
        sys.path.insert(0, str(source / "tests"))
        from test_updater_parser_cpu import EXE, LoopMachine

        for mode, reverse, gain in PROFILES:
            name = f"SS001_FIXED_{mode.upper()}_{'REVERSE' if reverse else 'NORMAL'}_{gain}X_OFFLINE.hex"
            image = load_hex(ROOT / "build" / name)
            payload = bytes(image.get(address, 0xFF) for address in range(0x4000))
            scenarios = (
                (0xFFFFFFFF, 1, 0, 1, False, 2048, 0),
                (0x12345678, 1, 1, 1, False, 2048, 0x12345678),
                (0x00FFFFFF, 1, 0, 1, True, 0, 0x00FFFFFF),
                (0x12345678, 0, 0, 256, False, 2048, 0x12345678),
            )
            for counter, enabled, erase, failures, cancel, blocks, final in scenarios:
                with self.subTest(profile=name, counter=counter, erase=erase, cancel=cancel):
                    machine = LoopMachine(EXE.read_bytes(), payload)
                    result = machine.run(counter=counter, enabled=enabled, erase=erase,
                                         token_failures=failures, cancel=cancel)
                    self.assertEqual(result["successful_data_blocks"], blocks)
                    self.assertEqual(result["final_host_counter"], final)
                    self.assertEqual(result["token_attempts"], failures + 1)
                    if erase:
                        self.assertEqual(bytes(machine.transmitted), b"\xff" * 0x4000)
                    if cancel:
                        self.assertEqual(bytes(machine.transmitted), b"")


if __name__ == "__main__":
    unittest.main()
