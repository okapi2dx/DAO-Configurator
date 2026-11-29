import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import build_integrated_verification as verification


def binary_image(path, size):
    records = verification.base.load_hex(path)
    return bytes(records.get(address, 255) for address in range(size))


class IntegratedVerificationTests(unittest.TestCase):
    def test_manifest_and_full_eeprom_comparison(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "candidates"
            manifest = verification.build(directory, compact_timer=True, fixed_analog_axis=True)
            self.assertEqual(verification.verify_set(directory), manifest)
            expected = manifest["comparisons"][-1]
            self.assertEqual(expected["changed_ranges"], [{"start": "0x2CB3", "end": "0x2CB3", "bytes": 1}])
            target = manifest["comparisons"][0]["variant"]
            backup = root / "backup.bin"
            repeat = root / "repeat.bin"
            readback = root / "readback.bin"
            original = bytearray(binary_image(verification.STOCK, 0x4000))
            original[0x3FFE] = 0x61
            updated = bytearray(binary_image(directory / target, 0x4000))
            updated[0x3FF0:0x3FF3] = bytes.fromhex("785634")
            updated[0x3FFE] = 0x61
            backup.write_bytes(original)
            repeat.write_bytes(original)
            readback.write_bytes(updated)
            def compare(path=None, repeat_path=None):
                return verification.compare_eeprom(directory, target, backup, path, backup_repeat=repeat_path,
                                                   fixed_analog_axis=True)

            result = compare(readback, repeat)
            self.assertEqual(result["backup_baseline"], verification.STOCK.name)
            self.assertTrue(result["readback_comparison_passed"])
            self.assertTrue(result["repeat_backup_matches"])
            single = compare(readback)
            self.assertFalse(single["repeat_backup_provided"])
            self.assertFalse(single["backup_comparison_passed"])
            self.assertFalse(single["readback_comparison_passed"])
            original[0x3FF0] ^= 1
            repeat.write_bytes(original)
            self.assertFalse(compare(repeat_path=repeat)["backup_comparison_passed"])
            original[0x3FF0] ^= 1
            repeat.write_bytes(original)
            with self.assertRaisesRegex(ValueError, "separate dump"):
                compare(repeat_path=backup)
            cold = root / "cold.bin"
            cold.write_bytes(updated)
            command = [sys.executable, str(Path(verification.__file__)), str(directory), "--verify",
                       "--profile", target, "--backup", str(backup), "--backup-repeat", str(repeat),
                       "--readback", str(readback), "--cold-readback", str(cold)]
            combined = subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertTrue(json.loads(combined.stdout)["cold_eeprom_comparison"]["readback_comparison_passed"])
            updated[0x1234] ^= 1
            cold.write_bytes(updated)
            combined = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(combined.returncode, 1)
            evidence = json.loads(combined.stdout)
            self.assertTrue(evidence["eeprom_comparison"]["readback_comparison_passed"])
            self.assertFalse(evidence["cold_eeprom_comparison"]["readback_comparison_passed"])
            updated[0x1234] ^= 1
            for address in (0x2CB3, 0x3F40, 0x3FFE):
                with self.subTest(address=address):
                    updated[address] ^= 1
                    readback.write_bytes(updated)
                    self.assertFalse(compare(readback)["readback_comparison_passed"])
                    updated[address] ^= 1
            original[0x3F40] ^= 1
            backup.write_bytes(original)
            self.assertFalse(compare()["backup_comparison_passed"])
            readback.write_bytes(updated[:-1])
            with self.assertRaisesRegex(ValueError, "16384 bytes"):
                compare(readback)
            report = (directory / target).with_suffix(".json")
            metadata = json.loads(report.read_text(encoding="utf-8"))
            metadata["profile"]["hold_ticks"] = 10
            report.write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "differs from its fixed settings"):
                verification.verify_set(directory)

    def test_profile_transition_and_stock_restoration(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "candidates"
            manifest = verification.build(directory, compact_timer=True, fixed_analog_axis=True)
            first, second = (entry["hex"] for entry in manifest["profiles"][:2])
            backup, repeat, readback = (root / name for name in ("before.bin", "repeat.bin", "after.bin"))
            baseline = bytearray(binary_image(directory / first, 0x4000))
            baseline[0x3FFE] = 0x61
            backup.write_bytes(baseline)
            repeat.write_bytes(baseline)
            updated = bytearray(binary_image(directory / second, 0x4000))
            updated[0x3FFE] = 0x61
            readback.write_bytes(updated)
            result = verification.compare_eeprom(directory, second, backup, readback,
                                                 backup_repeat=repeat, fixed_analog_axis=True)
            self.assertEqual(result["backup_baseline"], first)
            self.assertTrue(result["readback_comparison_passed"])
            backup.write_bytes(updated)
            repeat.write_bytes(updated)
            restored = bytearray(binary_image(verification.STOCK, 0x4000))
            restored[0x3FFE] = 0x61
            readback.write_bytes(restored)
            original = root / "original.bin"
            original.write_bytes(restored)
            result = verification.compare_eeprom(directory, verification.STOCK.name, backup, readback,
                                                 backup_repeat=repeat, fixed_analog_axis=True,
                                                 restore_reference=original)
            self.assertEqual(result["backup_baseline"], second)
            self.assertTrue(result["readback_comparison_passed"])
            self.assertTrue(result["exact_original_restored"])
            restored[0x3FF0] ^= 1
            readback.write_bytes(restored)
            result = verification.compare_eeprom(directory, verification.STOCK.name, backup, readback,
                                                 backup_repeat=repeat, fixed_analog_axis=True,
                                                 restore_reference=original)
            self.assertFalse(result["exact_original_restored"])
            self.assertFalse(result["readback_comparison_passed"])
            restored[0x3FF0] ^= 1
            restored[0x1234] ^= 1
            readback.write_bytes(restored)
            self.assertFalse(verification.compare_eeprom(
                directory, verification.STOCK.name, backup, readback,
                backup_repeat=repeat, fixed_analog_axis=True)["readback_comparison_passed"])

    def test_published_hex_through_updater_i2c_boot_and_cpu(self):
        project = Path.home() / "Documents/Codex/2026-11-04/ss001-v1-23"
        source = project / "restart-from-stock-20261122"
        work = project / "work"
        emulator = work / "emu8051"
        gcc = shutil.which("gcc")
        if not gcc or not emulator.is_dir():
            self.skipTest("GCC and the OEM emulator fixtures are required")
        sys.path[:0] = [str(source), str(source / "tests")]
        try:
            from test_oem_tt_angular_cpu import FIXTURE, instrument_ram_access
            from test_updater_parser_cpu import UpdaterParserInstructionTest
        finally:
            del sys.path[:2]

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            directory = root / "candidates"
            verification.build(directory, compact_timer=True, fixed_analog_axis=True)
            zero_hold = "zero_hold_angular_experimental.hex"
            verification.angular.build("digital", False, 1, 12, directory / zero_hold,
                                       hold_ticks=0, compact_timer=True)
            reverse_gain = "reverse_gain_angular_experimental.hex"
            verification.angular.build("analog", True, 10, 12, directory / reverse_gain,
                                       compact_timer=True, fixed_analog_axis=True)
            fixture = root / "angular.c"
            fixture.write_text(FIXTURE, encoding="ascii")
            opcodes = root / "opcodes.c"
            opcodes.write_text(instrument_ram_access((emulator / "opcodes.c").read_text(encoding="utf-8")),
                               encoding="utf-8")
            for name, code, instructions in (
                ("angular", fixture, opcodes),
                ("control", source / "tests/verify_fixed_reverse_cpu.c", emulator / "opcodes.c"),
                ("boot", work / "qa-stock-boot-i2c/probe.c", emulator / "opcodes.c"),
            ):
                subprocess.run([gcc, "-O2", "-I" + str(work), "-I" + str(emulator),
                                str(code), str(instructions), str(emulator / "core.c"),
                                str(emulator / "disasm.c"), "-o", str(root / (name + ".exe"))],
                               check=True, capture_output=True)
            stock = root / "stock.bin"
            stock.write_bytes(binary_image(verification.STOCK, 65536))
            for name, mode, reverse, gain, deadzone, _hold in (
                    *verification.profile_specs(True),
                    (zero_hold, "digital", False, 1, 12, 0),
                    (reverse_gain, "analog", True, 10, 12, None)):
                with self.subTest(profile=name):
                    path = directory / name
                    transmitted = UpdaterParserInstructionTest.assert_updater_roundtrip(
                        self, path, verification.base.load_hex(path))
                    eeprom, context, updated = (root / name for name in ("eeprom.bin", "context.bin", "updated.bin"))
                    eeprom.write_bytes(transmitted)
                    boot = subprocess.run([str(root / "boot.exe"), str(stock), str(eeprom), "165", "0", "97", "0",
                                           str(context), str(updated)], capture_output=True, text=True, timeout=60)
                    self.assertEqual(boot.returncode, 0, boot.stdout + boot.stderr)
                    evidence = json.loads(boot.stdout)
                    self.assertEqual(evidence["bus_faults"], 0)
                    self.assertEqual(evidence["resume_pc"], 0x1C78)
                    mapped = context.read_bytes()[384:384 + 65536]
                    self.assertEqual(len(mapped), 65536)
                    self.assertEqual(mapped[:0x3F40], transmitted[:0x3F40])
                    binary = root / "mapped.bin"
                    binary.write_bytes(mapped)
                    settings = [str(gain), str(int(reverse)), str(int(mode == "digital"))]
                    runner = ([str(root / "control.exe"), str(stock), str(binary)] if deadzone is None
                              else [str(root / "angular.exe"), str(binary), str(deadzone)])
                    result = subprocess.run(runner + settings, capture_output=True, text=True, timeout=60)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(name, result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
