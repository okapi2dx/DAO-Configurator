"""Run the paged-memory settings prototype on a synthetic 8051."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

import audit_full_tt_rom as full
from audit_paged_memory import prepare_sources
from rom_gate import parse_hex
from test_full_tt_rom import CPU_HARNESS, CPU_RUNNER
from tt_codec import checksum


class PagedRuntimeTest(unittest.TestCase):
    def run_fixture(self, page_scenario):
        gcc = shutil.which("gcc")
        if not gcc:
            self.skipTest("gcc required")
        emulator = Path(__file__).resolve().parents[2] / "work" / "emu8051"
        with tempfile.TemporaryDirectory(prefix="ss001-paged-cpu-") as temporary:
            folder = Path(temporary)
            firmware, motion = prepare_sources(folder)
            harness = folder / "paged_harness.c"
            # TT_OUTPUT_BUFFER is paged in this build, so the output objects
            # must have the same address space as the function arguments.
            source = CPU_HARNESS.replace(
                "uint8_t i, axis, buttons;",
                "uint8_t i; static __pdata uint8_t axis, buttons;",
            )
            if page_scenario == "deadzone":
                source = source.replace(
                    "void main(void) {",
                    "static __pdata uint8_t zone;\n"
                    "static __pdata int16_t value;\n"
                    "static __pdata uint8_t test_axis, test_buttons;\n"
                    "void main(void) {",
                )
                source = source.replace(
                    "for (i = 0; i < sizeof(emulated_slots); ++i)",
                    "for (zone = 0; zone <= 50; ++zone) {\n"
                    "    for (value = -128; value <= 127; ++value) {\n"
                    "        runtime.ready = 1; runtime.mode = 0; runtime.sensitivity = 10;\n"
                    "        runtime.deadzone = zone; runtime.hold_ms = 0;\n"
                    "        runtime.position = 127; runtime.pending = (int8_t)value;\n"
                    "        runtime.gate_direction = 0; runtime.gate_remaining_ms = 1;\n"
                    "        runtime.fraction = runtime.analog_direction = runtime.digital_direction = 0;\n"
                    "        runtime.analog_age = runtime.digital_age = runtime.hold_fraction = 0;\n"
                    "        if (!tt_runtime_step(&runtime, 1, 0, &test_axis, &test_buttons)) "
                    "{ test_status = 20; return; }\n"
                    "        if (value == 127) {\n"
                    "            if (runtime.gate_direction != -1) { test_status = 21; return; }\n"
                    "        } else if ((value + 1 > zone || value + 1 < -(int16_t)zone) != "
                    "(runtime.gate_direction != 0)) { test_status = 22; return; }\n"
                    "    }\n"
                    "}\n"
                    "    for (i = 0; i < sizeof(emulated_slots); ++i)",
                )
            if page_scenario == "crc":
                expected = [checksum(bytes((0xd5, 1, seq, 1, 0, 0, 0)))
                            for seq in range(256)]
                values = ",".join(str(value) for value in expected)
                source = source.replace(
                    "void main(void) {",
                    "static const __code uint8_t expected_crc[256] = {" + values + "};\n"
                    "static __pdata tt_settings crc_settings;\n"
                    "static __pdata tt_settings decoded_settings;\n"
                    "static __pdata uint8_t crc_record[8], decoded_sequence;\n"
                    "void main(void) {",
                )
                source = source.replace(
                    "for (i = 0; i < sizeof(emulated_slots); ++i)",
                    "crc_settings.sensitivity = 1;\n"
                    "    for (i = 0; ; ++i) {\n"
                    "        if (!tt_encode(&crc_settings, i, crc_record) || "
                    "crc_record[7] != expected_crc[i] || "
                    "!tt_decode(crc_record, &decoded_settings, &decoded_sequence) || "
                    "decoded_sequence != i) { test_status = 13; return; }\n"
                    "        crc_record[7] ^= 1;\n"
                    "        if (tt_decode(crc_record, &decoded_settings, &decoded_sequence)) "
                    "{ test_status = 17; return; }\n"
                    "        if (i == 255) break;\n"
                    "    }\n"
                    "    for (i = 0; i < sizeof(emulated_slots); ++i)",
                )
            if page_scenario == "validation":
                source = source.replace(
                    "void main(void) {",
                    "static __pdata tt_settings validation_settings;\n"
                    "static __pdata uint8_t validation_record[8];\n"
                    "void main(void) {",
                )
                source = source.replace(
                    "for (i = 0; i < sizeof(emulated_slots); ++i)",
                    "for (i = 0; ; ++i) {\n"
                    "    validation_settings.sensitivity = i;\n"
                    "    validation_settings.deadzone = 0; validation_settings.digital = 0;\n"
                    "    if (!!tt_encode(&validation_settings, 0, validation_record) != "
                    "(i >= 1 && i <= 10)) { test_status = 14; return; }\n"
                    "    validation_settings.sensitivity = 1; validation_settings.deadzone = i;\n"
                    "    if (!!tt_encode(&validation_settings, 0, validation_record) != "
                    "(i <= 50)) { test_status = 15; return; }\n"
                    "    validation_settings.deadzone = 0; validation_settings.digital = i;\n"
                    "    if (!!tt_encode(&validation_settings, 0, validation_record) != "
                    "(i <= 3)) { test_status = 16; return; }\n"
                    "    if (i == 255) break;\n"
                    "}\n"
                    "    for (i = 0; i < sizeof(emulated_slots); ++i)",
                )
            if page_scenario == "hid":
                source = source.replace(
                    "void main(void) {",
                    "static __pdata tt_settings hid_in, hid_out;\n"
                    "static __pdata uint8_t hid_report[8], gain, mode, high;\n"
                    "void main(void) {",
                )
                source = source.replace(
                    "for (i = 0; i < sizeof(emulated_slots); ++i)",
                    "for (gain = 1; gain <= 10; ++gain) {\n"
                    "    for (mode = 0; mode < 4; ++mode) {\n"
                    "        hid_in.sensitivity = gain; hid_in.digital = mode;\n"
                    "        hid_in.deadzone = 50; hid_in.hold_ms = 255;\n"
                    "        if (!tt_hid_encode(&hid_in, hid_report) ||\n"
                    "            hid_report[0] != 0x74 || hid_report[1] != 1 ||\n"
                    "            hid_report[2] != (((mode & 1) << 1) | (mode >> 1)) ||\n"
                    "            hid_report[3] != 50 || hid_report[4] != 255 || hid_report[5] ||\n"
                    "            (((uint16_t)hid_report[7] << 8) | hid_report[6]) != gain * 100u ||\n"
                    "            !tt_hid_decode(hid_report, &hid_out) ||\n"
                    "            hid_out.sensitivity != gain || hid_out.digital != mode ||\n"
                    "            hid_out.deadzone != 50 || hid_out.hold_ms != 255)\n"
                    "            { test_status = 23; return; }\n"
                    "        high = hid_report[7]; hid_report[7] ^= 1;\n"
                    "        hid_out.sensitivity = 255;\n"
                    "        if (tt_hid_decode(hid_report, &hid_out) || hid_out.sensitivity != 255)\n"
                    "            { test_status = 24; return; }\n"
                    "        hid_report[7] = high; hid_report[3] = 51;\n"
                    "        if (tt_hid_decode(hid_report, &hid_out) ||\n"
                    "            tt_hid_decode(0, &hid_out) || tt_hid_decode(hid_report, 0) ||\n"
                    "            tt_hid_encode(0, hid_report) || tt_hid_encode(&hid_in, 0))\n"
                    "            { test_status = 25; return; }\n"
                    "    }\n"
                    "}\n"
                    "    for (i = 0; i < sizeof(emulated_slots); ++i)",
                )
            if page_scenario == "corrupt_slot":
                source = source.replace(
                    "if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 127 || buttons ||\n"
                    "        !tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 128 || buttons) {",
                    "emulated_slots[15] ^= 1;\n"
                    "    if (!tt_runtime_restore(&runtime, 127) || "
                    "!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || "
                    "axis != 127 || buttons || "
                    "!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || "
                    "axis != 127 || buttons != 0x10) { test_status = 18; return; }\n"
                    "    test_status = 0x51; for (;;) {}\n"
                    "    if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 127 || buttons ||\n"
                    "        !tt_runtime_step(&runtime, 1, 0, &axis, &buttons) || axis != 128 || buttons) {",
                )
            if page_scenario in ("change", "restore"):
                source = source.replace("__sfr __at(0xB0) test_status;",
                                        "__sfr __at(0xB0) test_status;\n__sfr __at(0xA0) test_page;")
                if page_scenario == "restore":
                    page_change = "test_page ^= 1; test_page ^= 1;\n"
                else:
                    page_change = "test_page ^= 1;\n"
                source = source.replace(
                    "if (!tt_runtime_restore(&runtime, 127)) { test_status = 3; return; }",
                    page_change +
                    "    if (!tt_runtime_step(&runtime, 1, 0, &axis, &buttons)) "
                    "{ test_status = 12; return; }\n"
                    "    if (!tt_runtime_restore(&runtime, 127)) { test_status = 3; return; }",
                )
            harness.write_text(source, encoding="ascii")
            sources = [*(firmware / (name + ".c") for name in full.INTEGRATED_COMPONENTS),
                       firmware / "tt_ep0.c", firmware / "tt_runtime.c",
                       firmware / "tt_small_motion.c", harness]
            objects = []
            for src in sources:
                obj = folder / (src.stem + ".rel")
                subprocess.run([full.locate_sdcc(), "-mmcs51", "--model-small",
                                "--opt-code-size", *full.FLAGS,
                                "-DSS001_TT_PAGED_BUFFER", "-DSS001_TT_PAGED_CRC",
                                "-I" + str(firmware),
                                "-I" + str(motion), "-c", "-o", str(obj), str(src)],
                               cwd=folder, check=True, capture_output=True)
                objects.append(obj)
            image = folder / "test.ihx"
            subprocess.run([full.locate_sdcc(), "-mmcs51", "--model-small",
                            "--code-size", "0x3F40", "-o", str(image),
                            *(str(obj) for obj in objects)],
                           cwd=folder, check=True, capture_output=True)
            rom = bytearray([255] * 65536)
            for address, value in parse_hex(image).items():
                rom[address] = value
            binary = folder / "test.bin"
            binary.write_bytes(rom)
            runner_source = folder / "runner.c"
            runner_source.write_text(CPU_RUNNER.replace("100000", "30000000"), encoding="ascii")
            runner = folder / "runner.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(runner_source),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            result = subprocess.run([str(runner), str(binary)], capture_output=True, text=True, timeout=10)
            return result

    def test_paged_save_restore_and_motion(self):
        result = self.run_fixture(page_scenario="stable")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_page_change_hides_active_runtime(self):
        result = self.run_fixture(page_scenario="change")
        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
        self.assertIn("0x0C", result.stdout)

    def test_restoring_page_before_runtime_access(self):
        result = self.run_fixture(page_scenario="restore")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_paged_crc_matches_reference_for_all_sequences(self):
        result = self.run_fixture(page_scenario="crc")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_paged_validation_all_byte_values(self):
        result = self.run_fixture(page_scenario="validation")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_paged_hid_payload_roundtrip_and_rejection(self):
        result = self.run_fixture(page_scenario="hid")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_paged_corrupt_new_slot_recovers_older_settings(self):
        result = self.run_fixture(page_scenario="corrupt_slot")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_deadzone_all_signed_values_on_8051(self):
        result = self.run_fixture(page_scenario="deadzone")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
