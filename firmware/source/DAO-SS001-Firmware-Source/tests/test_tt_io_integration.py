"""Exercise USB-to-journal behavior and link the real candidate I/O drivers."""

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from audit_full_tt_rom import FIRMWARE, INTEGRATED_COMPONENTS, MOTION
from audit_paged_memory import link_paged_overlay, measure_fixed, measure_fixed_size_samples, measure_fixed_gain_mode_matrix, measure_oem_reuse_budget, measure_stock_motion_reuse_bound, measure_with_io, prepare_sources
from rom_component_budget import locate_sdcc
from rom_gate import parse_hex


class TtIoIntegrationTest(unittest.TestCase):
    def test_fixed_sensitivity_mode_matrix_preserves_capacity_and_closed_gate(self):
        matrix = measure_fixed_gain_mode_matrix()
        self.assertEqual(matrix["sensitivity_mode_pairs_checked"], 40)
        self.assertEqual({(row["sensitivity"], row["mode"]) for row in matrix["results"]},
                         {(sensitivity, mode) for sensitivity in range(1, 11)
                          for mode in range(4)})
        self.assertTrue(matrix["all_partial_links_fit"])
        self.assertLessEqual(matrix["maximum_partial_link_rom_bytes"], 280)
        self.assertGreaterEqual(matrix["minimum_partial_link_headroom_bytes"], 1680)
        self.assertFalse(matrix["exhaustive_settings_coverage"])
        self.assertFalse(matrix["oem_tt_hook_implemented"])
        self.assertFalse(matrix["firmware_ready_to_flash"])

    def test_fixed_sensitivity_mode_matrix_with_maximum_deadzone_and_hold(self):
        matrix = measure_fixed_gain_mode_matrix(deadzone=50, hold_ms=255)
        self.assertEqual(matrix["fixed_deadzone"], 50)
        self.assertEqual(matrix["fixed_hold_ms"], 255)
        self.assertEqual(matrix["sensitivity_mode_pairs_checked"], 40)
        self.assertTrue(matrix["all_partial_links_fit"])
        self.assertLessEqual(matrix["maximum_partial_link_rom_bytes"], 603)
        self.assertGreaterEqual(matrix["minimum_partial_link_headroom_bytes"], 1357)
        self.assertFalse(matrix["firmware_ready_to_flash"])

    def test_fixed_sensitivity_mode_matrix_with_maximum_deadzone_and_zero_hold(self):
        matrix = measure_fixed_gain_mode_matrix(deadzone=50, hold_ms=0)
        self.assertEqual(matrix["fixed_deadzone"], 50)
        self.assertEqual(matrix["fixed_hold_ms"], 0)
        self.assertEqual(matrix["sensitivity_mode_pairs_checked"], 40)
        self.assertTrue(matrix["all_partial_links_fit"])
        self.assertLessEqual(matrix["maximum_partial_link_rom_bytes"], 407)
        self.assertGreaterEqual(matrix["minimum_partial_link_headroom_bytes"], 1553)
        self.assertFalse(matrix["exhaustive_settings_coverage"])
        self.assertFalse(matrix["oem_tt_hook_implemented"])
        self.assertFalse(matrix["firmware_ready_to_flash"])

    def test_fixed_sensitivity_mode_matrix_with_intermediate_deadzone_and_hold(self):
        matrix = measure_fixed_gain_mode_matrix(deadzone=25, hold_ms=128)
        self.assertEqual(matrix["fixed_deadzone"], 25)
        self.assertEqual(matrix["fixed_hold_ms"], 128)
        self.assertEqual(matrix["sensitivity_mode_pairs_checked"], 40)
        self.assertTrue(matrix["all_partial_links_fit"])
        self.assertLessEqual(matrix["maximum_partial_link_rom_bytes"], 603)
        self.assertGreaterEqual(matrix["minimum_partial_link_headroom_bytes"], 1357)
        self.assertFalse(matrix["exhaustive_settings_coverage"])
        self.assertFalse(matrix["firmware_ready_to_flash"])

    def test_fixed_sensitivity_mode_matrix_with_zero_deadzone_and_maximum_hold(self):
        matrix = measure_fixed_gain_mode_matrix(deadzone=0, hold_ms=255)
        self.assertEqual(matrix["fixed_deadzone"], 0)
        self.assertEqual(matrix["fixed_hold_ms"], 255)
        self.assertEqual(matrix["sensitivity_mode_pairs_checked"], 40)
        self.assertTrue(matrix["all_partial_links_fit"])
        self.assertLessEqual(matrix["maximum_partial_link_rom_bytes"], 473)
        self.assertGreaterEqual(matrix["minimum_partial_link_headroom_bytes"], 1487)
        self.assertFalse(matrix["exhaustive_settings_coverage"])
        self.assertFalse(matrix["oem_tt_hook_implemented"])
        self.assertFalse(matrix["firmware_ready_to_flash"])

    def test_oem_reuse_budget_is_explicitly_unqualified(self):
        budget = measure_oem_reuse_budget()
        self.assertEqual(budget["full_io_with_descriptor_overflow_bytes"], 1076)
        self.assertEqual(budget["motion_removal_saving_bytes"], 520)
        self.assertEqual(budget["remaining_overflow_after_motion_removal_bytes"], 556)
        self.assertEqual(budget["candidate_module_cseg_total_bytes"], 1124)
        self.assertEqual(budget["usb_i2c_driver_cseg_upper_bound_bytes"], 734)
        self.assertEqual(budget["minimum_usb_i2c_driver_savings_before_hooks_bytes"], 556)
        self.assertEqual(budget["minimum_driver_savings_fraction_before_hooks"], 0.7575)
        self.assertEqual(budget["largest_single_driver_cseg_upper_bound_bytes"], 448)
        self.assertEqual(budget["minimum_overflow_if_only_one_driver_removed_bytes"], 108)
        self.assertEqual(budget["hypothetical_headroom_if_both_drivers_entirely_removed_bytes"], 178)
        self.assertFalse(budget["usb_i2c_driver_removal_implemented"])
        self.assertFalse(budget["candidate_module_savings_verified"])
        self.assertFalse(budget["actual_oem_entrypoint_abi_verified"])
        self.assertFalse(budget["firmware_ready_to_flash"])

    def test_fixed_firmware_header_rejects_invalid_or_missing_macros(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed settings preprocessor checks")
        base = ("-DSS001_TT_BUILD_FIXED", "-DSS001_TT_FIXED_SENSITIVITY=10",
                "-DSS001_TT_FIXED_DEADZONE=0", "-DSS001_TT_FIXED_HOLD_MS=0",
                "-DSS001_TT_FIXED_MODE=0")
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-settings-guard-") as tmp:
            source = Path(tmp) / "guard.c"
            source.write_text('#include "tt_runtime.h"\n', encoding="ascii")
            for flags, accepted in ((base, True),
                                    (base + ("-DSS001_TT_FIXED_ROM_MINIMAL",), True),
                                    (("-DSS001_TT_FIXED_ROM_MINIMAL",), False),
                                    (base[:-1], False),
                                    (base[:-3] + ("-DSS001_TT_FIXED_DEADZONE=51",)
                                     + base[-2:], False),
                                    (base[:-1] + ("-DSS001_TT_FIXED_MODE=4",), False)):
                result = subprocess.run([gcc, "-E", "-I" + str(FIRMWARE),
                                         "-I" + str(MOTION), *flags, str(source)],
                                        capture_output=True, timeout=10)
                self.assertEqual(result.returncode == 0, accepted, flags)

    def test_fixed_settings_sample_budget_keeps_flash_gate_closed(self):
        result = measure_fixed_size_samples()
        self.assertEqual(len(result["samples"]), 13)
        self.assertTrue(result["all_samples_fit_partial_link"])
        self.assertLessEqual(result["largest_sample_rom_bytes"], 569)
        self.assertLessEqual(result["smallest_sample_rom_bytes"], result["largest_sample_rom_bytes"])
        self.assertGreaterEqual(result["minimum_partial_link_headroom_bytes"], 0)
        unity_gain_deadzone = next(sample for sample in result["samples"]
                                   if sample["settings"] == {
                                       "sensitivity": 10, "deadzone": 50,
                                       "hold_ms": 255, "mode": 3})
        self.assertLessEqual(unity_gain_deadzone["rom_bytes"], 550)
        self.assertFalse(result["exhaustive_settings_coverage"])
        self.assertFalse(result["oem_usb_and_i2c_adapter_linked"])
        self.assertFalse(result["oem_tt_hook_implemented"])
        self.assertFalse(result["firmware_ready_to_flash"])

    def test_fixed_oem_ep0_passthrough_rom_budget(self):
        """Catch growth in the fixed partial build that delegates EP0 to stock."""
        result = measure_fixed_size_samples(with_oem_passthrough=True)
        self.assertTrue(result["fixed_oem_ep0_passthrough_linked"])
        self.assertTrue(result["all_samples_fit_partial_link"])
        self.assertLessEqual(result["largest_sample_rom_bytes"], 603)
        self.assertGreaterEqual(result["minimum_partial_link_headroom_bytes"], 0)
        self.assertFalse(result["oem_usb_and_i2c_adapter_linked"])
        self.assertFalse(result["oem_tt_hook_implemented"])
        self.assertFalse(result["firmware_ready_to_flash"])

    def test_fixed_runtime_initializes_selected_settings_without_eeprom(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed runtime fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-runtime-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            settings = {"SENSITIVITY": 5, "DEADZONE": 12, "HOLD_MS": 30, "MODE": 3}
            subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                            *(f"-DSS001_TT_FIXED_{key}={value}" for key, value in settings.items()),
                            "-I" + str(FIRMWARE), "-I" + str(MOTION),
                            str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                            str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                            "-o", str(binary)], check=True, capture_output=True, timeout=45)
            subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_minimal_fixed_runtime_without_paged_singleton(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for minimal fixed runtime fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-minimal-runtime-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                            "-DSS001_TT_FIXED_ROM_MINIMAL",
                            "-DSS001_TT_FIXED_SENSITIVITY=5",
                            "-DSS001_TT_FIXED_DEADZONE=12",
                            "-DSS001_TT_FIXED_HOLD_MS=30",
                            "-DSS001_TT_FIXED_MODE=3",
                            "-I" + str(FIRMWARE), "-I" + str(MOTION),
                            str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                            str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                            "-o", str(binary)], check=True, capture_output=True, timeout=45)
            subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_fixed_hold_boundary_values_survive_runtime_ram_changes(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed hold boundary checks")
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-hold-boundaries-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            for hold_ms in (1, 254):
                with self.subTest(hold_ms=hold_ms):
                    subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                                    "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                                    "-DSS001_TT_FIXED_SENSITIVITY=10",
                                    "-DSS001_TT_FIXED_DEADZONE=50",
                                    f"-DSS001_TT_FIXED_HOLD_MS={hold_ms}",
                                    "-DSS001_TT_FIXED_MODE=0",
                                    "-I" + str(FIRMWARE), "-I" + str(MOTION),
                                    str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                                    str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                                    "-o", str(binary)], check=True, capture_output=True, timeout=45)
                    subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_zero_deadzone_fixed_runtime_passes_every_edge(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed runtime fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-zero-deadzone-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            for sensitivity, mode in ((1, 0), (10, 0), (10, 1), (10, 2), (10, 3)):
                with self.subTest(sensitivity=sensitivity, mode=mode):
                    subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                                    "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                                    f"-DSS001_TT_FIXED_SENSITIVITY={sensitivity}",
                                    "-DSS001_TT_FIXED_DEADZONE=0", "-DSS001_TT_FIXED_HOLD_MS=0",
                                    f"-DSS001_TT_FIXED_MODE={mode}",
                                    "-I" + str(FIRMWARE), "-I" + str(MOTION),
                                    str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                                    str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                                    "-o", str(binary)], check=True, capture_output=True, timeout=45)
                    subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_fixed_analog_modes_with_hold_keep_motion(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed runtime fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-analog-hold-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            for mode in (0, 2):
                with self.subTest(mode=mode):
                    subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                                    "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                                    "-DSS001_TT_FIXED_SENSITIVITY=10",
                                    "-DSS001_TT_FIXED_DEADZONE=0", "-DSS001_TT_FIXED_HOLD_MS=255",
                                    f"-DSS001_TT_FIXED_MODE={mode}",
                                    "-I" + str(FIRMWARE), "-I" + str(MOTION),
                                    str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                                    str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                                    "-o", str(binary)], check=True, capture_output=True, timeout=45)
                    subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_fixed_all_modes_deadzone_and_max_hold(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed runtime fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-zone-hold-") as tmp:
            binary = Path(tmp) / "fixed-runtime.exe"
            for sensitivity in (1, 10):
                for mode in (0, 1, 2, 3):
                    with self.subTest(sensitivity=sensitivity, mode=mode):
                        subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                                        "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                                        f"-DSS001_TT_FIXED_SENSITIVITY={sensitivity}",
                                        "-DSS001_TT_FIXED_DEADZONE=50",
                                        "-DSS001_TT_FIXED_HOLD_MS=255",
                                        f"-DSS001_TT_FIXED_MODE={mode}",
                                        "-I" + str(FIRMWARE), "-I" + str(MOTION),
                                        str(FIRMWARE / "tt_runtime.c"), str(FIRMWARE / "tt_small_motion.c"),
                                        str(Path(__file__).with_name("tt_fixed_runtime_fixture.c")),
                                        "-o", str(binary)], check=True, capture_output=True, timeout=45)
                        subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_build_time_fixed_settings_rom_experiment(self):
        _, report = link_paged_overlay(fixed_config=True)
        self.assertTrue(report["build_time_fixed_settings"])
        self.assertFalse(report["usb_event_service_and_i2c_driver_linked"])
        for settings in ((10, 0, 0, 0), (5, 12, 30, 3), (1, 50, 255, 3)):
            with self.subTest(settings=settings):
                _, fixed_io = link_paged_overlay(
                    with_io=True, fixed_config=True,
                    sensitivity=settings[0], deadzone=settings[1],
                    hold_ms=settings[2], mode=settings[3])
                self.assertTrue(fixed_io["fixed_oem_ep0_passthrough_linked"])
                self.assertFalse(fixed_io["usb_event_service_and_i2c_driver_linked"])
                self.assertFalse(fixed_io["oem_usb_and_i2c_adapter_linked"])
                self.assertEqual(set(fixed_io["module_cseg_bytes"]),
                                 {"tt_small_motion", "tt_runtime", "tt_usb_service"})
                self.assertLessEqual(fixed_io["candidate_rom_bytes"], 661)
                self.assertFalse(fixed_io["hardware_validated"])
        self.assertFalse(report["hardware_validated"])
        self.assertLessEqual(report["candidate_rom_bytes"], 661)
        self.assertLess(int(report["candidate_last_address"], 16), 0x3F40)

    def test_fixed_settings_change_compiled_rom_deterministically(self):
        first_image, first = link_paged_overlay(with_io=True, fixed_config=True,
                                                sensitivity=10, deadzone=0,
                                                hold_ms=0, mode=0)
        second_image, second = link_paged_overlay(with_io=True, fixed_config=True,
                                                  sensitivity=5, deadzone=12,
                                                  hold_ms=30, mode=3)
        repeated_image, repeated = link_paged_overlay(with_io=True, fixed_config=True,
                                                      sensitivity=10, deadzone=0,
                                                      hold_ms=0, mode=0)
        self.assertNotEqual(first_image, second_image)
        self.assertEqual(first_image, repeated_image)
        self.assertEqual(first["fixed_settings"], repeated["fixed_settings"])
        self.assertNotEqual(first["fixed_settings"], second["fixed_settings"])
        self.assertTrue(first["fixed_oem_ep0_passthrough_linked"])

    def test_each_fixed_setting_changes_compiled_rom(self):
        base = {"sensitivity": 5, "deadzone": 12, "hold_ms": 30, "mode": 0}
        reference, _ = link_paged_overlay(with_io=True, fixed_config=True, **base)
        for key, value in (("sensitivity", 10), ("deadzone", 50),
                           ("hold_ms", 255), ("mode", 1)):
            changed = {**base, key: value}
            with self.subTest(setting=key):
                image, report = link_paged_overlay(with_io=True, fixed_config=True,
                                                   **changed)
                self.assertNotEqual(reference, image)
                self.assertEqual(report["fixed_settings"], changed)
                self.assertLessEqual(report["candidate_rom_bytes"], 661)

    def test_fixed_usb_passes_all_setup_requests_to_stock(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for fixed USB pass-through fixture")
        fixture = r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "tt_usb_service.h"

int main(void) {
    tt_usb_transfer transfer;
    uint8_t setup[8] = {0};
    unsigned int request;
    memset(&transfer, 0xA5, sizeof(transfer));
    tt_usb_cancel(&transfer);
    assert(transfer.phase == TT_USB_IDLE);
    for (request = 0; request < 256; ++request) {
        setup[1] = (uint8_t)request;
        transfer.phase = TT_USB_OUT;
        assert(tt_usb_setup(&transfer, setup, (uint16_t)(request + 0x100)) == TT_EP0_OEM);
        assert(transfer.phase == TT_USB_IDLE);
        assert(transfer.token == request + 0x100);
        assert(tt_usb_service(&transfer, (uint16_t)request, 0) == TT_USB_NO_WORK);
        assert(tt_usb_service(&transfer, (uint16_t)(request + 0x100), 0) == TT_USB_NO_WORK);
        assert(transfer.phase == TT_USB_IDLE);
        assert(transfer.payload[0] == 0xA5);
        assert(setup[1] == request);
    }
    return 0;
}
'''
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-oem-usb-") as tmp:
            source = Path(tmp) / "fixture.c"
            binary = Path(tmp) / "fixture.exe"
            source.write_text(fixture, encoding="ascii")
            subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                            "-DSS001_TT_SMALL_RUNTIME", "-DSS001_TT_BUILD_FIXED",
                            "-DSS001_TT_FIXED_ROM_MINIMAL",
                            "-DSS001_TT_FIXED_SENSITIVITY=10",
                            "-DSS001_TT_FIXED_DEADZONE=0",
                            "-DSS001_TT_FIXED_HOLD_MS=0",
                            "-DSS001_TT_FIXED_MODE=0",
                            "-I" + str(FIRMWARE), "-I" + str(MOTION),
                            str(FIRMWARE / "tt_usb_service.c"), str(source),
                            "-o", str(binary)], check=True, capture_output=True, timeout=45)
            subprocess.run([str(binary)], check=True, capture_output=True, timeout=10)

    def test_minimal_fixed_build_omits_unused_feature_handlers(self):
        _, compact = link_paged_overlay(fixed_config=True)
        _, baseline = link_paged_overlay(fixed_config=True, fixed_rom_minimal=False)
        self.assertTrue(compact["fixed_rom_minimal"])
        self.assertFalse(baseline["fixed_rom_minimal"])
        self.assertGreaterEqual(baseline["candidate_rom_bytes"] - compact["candidate_rom_bytes"], 24)
        self.assertFalse(compact["oem_usb_and_i2c_adapter_linked"])

    def test_build_time_settings_are_selectable_and_validated(self):
        report = measure_fixed(sensitivity=5, deadzone=12, hold_ms=30, mode=3)
        self.assertEqual(report["fixed_settings"],
                         {"sensitivity": 5, "deadzone": 12, "hold_ms": 30, "mode": 3})
        self.assertFalse(report["firmware_ready_to_flash"])
        self.assertFalse(report["usb_event_service_and_i2c_driver_linked"])
        for settings in ({"sensitivity": 0}, {"sensitivity": 11},
                         {"deadzone": 51}, {"hold_ms": -1},
                         {"hold_ms": 256}, {"mode": 4}):
            with self.subTest(settings=settings), self.assertRaises(ValueError):
                measure_fixed(**settings)

    def test_usb_request_and_interrupted_eeprom_save(self):
        gcc = shutil.which("gcc")
        if gcc is None:
            self.skipTest("GCC required for USB/I2C fixture")
        with tempfile.TemporaryDirectory(prefix="ss001-io-fixture-") as tmp:
            folder = Path(tmp)
            (folder / "mp01006_usb_candidate.h").write_text(
                "#include <stdint.h>\n"
                "uint8_t ss001_mp_ep0_read_candidate(uint8_t *, uint8_t, uint8_t);\n"
                "uint8_t ss001_mp_ep0_send(const uint8_t *, uint8_t);\n"
                "void ss001_mp_ep0_reject_candidate(void);\n", encoding="ascii")
            (folder / "mp01006_at24c128_writer.h").write_text(
                "#include <stdint.h>\n"
                '#include "at24c128_write.h"\n'
                "uint8_t ss001_mp_at24c128_read_candidate("
                "uint8_t, uint8_t, uint16_t, uint8_t *, uint8_t);\n"
                "uint8_t ss001_mp_at24c128_write_candidate("
                "uint8_t, uint8_t, uint16_t, uint8_t, uint8_t);\n", encoding="ascii")
            sources = [*(FIRMWARE / f"{name}.c" for name in INTEGRATED_COMPONENTS),
                       *(FIRMWARE / f"tt_{name}.c" for name in
                         ("small_motion", "runtime", "ep0", "usb_service", "slots_at24c128")),
                       Path(__file__).with_name("tt_io_fixture.c")]
            binary = folder / "tt_io_fixture.exe"
            subprocess.run(
                [gcc, "-std=c99", "-Wall", "-Wextra", "-Werror",
                 "-DSS001_TT_SMALL_RUNTIME", "-DSS001_EXPERIMENTAL_MP01006",
                 "-DTT_EEPROM_SLOT0=0x100", "-DTT_EEPROM_SLOT1=0x140",
                 "-DTT_EEPROM_DEVICE=0", "-DTT_EEPROM_POLL_ATTEMPTS=16",
                 "-I" + str(folder), "-I" + str(FIRMWARE), "-I" + str(MOTION),
                 *(str(source) for source in sources), "-o", str(binary)],
                check=True, timeout=45)
            subprocess.run([str(binary)], check=True, timeout=10)

    def test_usb_and_i2c_drivers_link_with_the_8051_core(self):
        report = measure_with_io()
        self.assertTrue(report["usb_event_service_and_i2c_driver_linked"])
        self.assertFalse(report["hardware_validated"])
        self.assertLessEqual(report["candidate_rom_bytes"], 2987)
        self.assertEqual(report["combined_bytes_over_oem_window"],
                         report["bytes_over_oem_window"] + report["feature_descriptor_rom_bytes"])
        self.assertFalse(report["descriptor_fits_after_overlay"])
        self.assertFalse(report["descriptor_and_overlay_placement_qualified"])
        self.assertEqual(int(report["descriptor_start_after_overlay"], 16),
                         int(report["candidate_last_address"], 16) + 1)

    def test_stock_motion_size_bound_excludes_unimplemented_hook(self):
        report = measure_stock_motion_reuse_bound()
        self.assertFalse(report["descriptor_fits_after_motion_reuse_candidate"])
        self.assertEqual(int(report["descriptor_start_after_motion_reuse_candidate"], 16),
                         0x3798 + report["without_added_motion_rom_bytes"])
        self.assertEqual(report["motion_omission_saving_bytes"],
                         report["baseline_rom_bytes"] - report["without_added_motion_rom_bytes"])
        self.assertGreater(report["remaining_excess_before_hooks_bytes"], 0)
        self.assertEqual(report["minimum_additional_savings_before_hooks_bytes"],
                         report["remaining_excess_before_hooks_bytes"])
        self.assertEqual(report["oem_reuse_candidate_module_cseg_bytes"]["mp01006_at24c128_reader"],
                         448)
        self.assertFalse(report["candidate_cseg_bytes_are_independently_removable"])
        self.assertFalse(report["additional_oem_hook_rom_bytes_known"])
        self.assertFalse(report["oem_motion_hook_implemented"])
        self.assertFalse(report["configurable_motion_supported"])
        self.assertFalse(report["firmware_ready_to_flash"])

    def test_serialized_writer_on_virtual_i2c_pins(self):
        self.run_wire_fixture("mp_at24_write_fixture", "run_mp_at24_write",
                              ("mp01006_serial_candidate", "mp01006_serial_restart",
                               "mp01006_at24c128_reader"),
                              [[str(n)] for n in (0, 1, 2, 3, 4, 5, 7, 8, 9, 10, 11, 12, 13, 14)])

    def test_paged_ep0_buffers_on_virtual_fifo(self):
        self.run_wire_fixture("usb_fifo_lengths_fixture", "run_usb_fifo_lengths",
                              ("mp01006_usb_candidate",), [[]])

    def test_paged_i2c_read_boundaries_on_virtual_pins(self):
        self.run_wire_fixture("mp_at24_reader_fixture", "run_mp_at24_reader",
                              ("mp01006_serial_candidate", "mp01006_serial_restart",
                               "mp01006_at24c128_reader"),
                              [[str(n)] for n in range(11)])

    def run_wire_fixture(self, fixture_name, runner_name, driver_names, cases):
        work = FIRMWARE.parents[1] / "work"
        emulator = work / "emu8051"
        with tempfile.TemporaryDirectory(prefix="tt-paged-wire-") as tmp:
            folder = Path(tmp)
            _, motion = prepare_sources(folder)
            fixture = folder / "fixture.c"
            # Keep paged state separate from the runner's FF00 result mailbox.
            src = (work / (fixture_name + ".c")).read_text()
            src = src.replace("static __xdata uint8_t data", "static __pdata uint8_t data")
            src = src.replace("__xdata __at(0xfe40) unsigned char buffer[18];",
                              "static __pdata unsigned char buffer[18];")
            fixture.write_text(src.replace("void main(void)", "__sfr __at(0xa0) page;\nvoid main(void)")
                               .replace("enabled=0;", "page=0x80;enabled=0;")
                               .replace("fixture_db=0x55;", "page=0x80;fixture_db=0x55;"))
            compiler = locate_sdcc()
            sources = [fixture, *(motion / (name + ".c") for name in driver_names)]
            for source in sources:
                subprocess.run([compiler, "--opt-code-size", "-DSS001_EXPERIMENTAL_MP01006",
                                "-DSS001_TT_IO_OVERLAY", "-DSS001_SERIALIZED_ROUTER",
                                "-DSS001_AT24_WRITE_CANDIDATE", "-DSS001_COMPACT_IDATA_STATE",
                                "-I" + str(motion), "-c", str(source)], cwd=folder,
                               check=True, capture_output=True)
            subprocess.run([compiler, "-o", "writer.ihx", *(s.stem + ".rel" for s in sources)],
                           cwd=folder, check=True, capture_output=True)
            rom = bytearray([255]) * 65536
            for addr, value in parse_hex(folder / "writer.ihx").items():
                rom[addr] = value
            binary = folder / "writer.bin"
            binary.write_bytes(rom)
            runner = folder / "runner.exe"
            subprocess.run(["gcc", "-O2", "-I" + str(emulator), str(work / (runner_name + ".c")),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            for case in cases:
                with self.subTest(case=case):
                    subprocess.run([str(runner), str(binary), *case], check=True,
                                   capture_output=True, timeout=15)
