import hashlib
import json
from pathlib import Path
import sys
import subprocess
import tempfile
import unittest

from build_fixed_oem_profile import build, SENSOR_FIRST_PERIOD_MS, NATIVE_REPEAT_PERIOD_MS
from verify_fixed_oem_profile import compare_backup, compare_readback, verify
from rom_gate import STOCK, parse_hex


class VerifyFixedOEMProfile(unittest.TestCase):
    def test_known_profile_transitions_and_partial_image_rejection(self):
        root = Path(__file__).resolve().parents[1]
        profiles = sorted((root / 'build').glob('SS001_*_OFFLINE.hex'))
        stock = parse_hex(STOCK)
        images = {path: parse_hex(path) for path in profiles}
        def padded(image):
            return bytes(image.get(i, 0xff) for i in range(0x4000))
        def digest(data):
            return hashlib.sha256(data).hexdigest().upper()

        for previous_path, previous in images.items():
            backup = padded(previous)
            for target_path, target in images.items():
                with self.subTest(previous=previous_path.name, target=target_path.name):
                    result = compare_backup(target, stock, backup, digest(backup), previous)
                    self.assertTrue(result['backup_comparison_passed'])
                    count = sum(previous[i] != target[i] for i in stock)
                    self.assertEqual(result['intended_previous_profile_changes']['bytes'],
                                     count if result['application_baseline'] == 'verified_previous_profile' else 0)
                    self.assertEqual(result['backup_sha256'], digest(backup).lower())

        target_path = root / 'build' / 'SS001_DIGITAL_DZ12_H30_OFFLINE.hex'
        previous_path = root / 'build' / 'SS001_DIGITAL_DZ12_H0_OFFLINE.hex'
        target, previous = images[target_path], images[previous_path]
        backup = padded(previous)
        self.assertFalse(compare_backup(target, stock, backup, digest(backup))['backup_comparison_passed'])
        partial = bytearray(padded(stock))
        changed = [i for i in stock if target[i] != stock[i]]
        self.assertGreater(len(changed), 1)
        partial[changed[0]] = target[changed[0]]
        result = compare_backup(target, stock, bytes(partial), digest(partial))
        self.assertEqual(result['application_baseline'], 'unrecognized_or_partial_application')
        self.assertFalse(result['backup_comparison_passed'])
        self.assertTrue(compare_readback(target, backup, digest(backup), padded(target),
                                         digest(padded(target)))['readback_comparison_passed'])

        with tempfile.TemporaryDirectory() as directory:
            before = Path(directory) / 'before.bin'
            before.write_bytes(backup)
            base = [sys.executable, str(root / 'verify_fixed_oem_profile.py'), str(target_path)]
            args = ['--backup', str(before), '--backup-sha256', digest(backup)]
            result = subprocess.run(base + args + ['--previous-profile', str(previous_path)],
                                    capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            comparison = json.loads(result.stdout)[0]['backup_comparison']
            self.assertEqual(comparison['verified_previous_profile_sha256'],
                             hashlib.sha256(previous_path.read_bytes()).hexdigest())
            self.assertEqual(comparison['application_baseline'], 'verified_previous_profile')
            result = subprocess.run(base + args, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)

    def test_post_write_readback_comparison_and_cli(self):
        root = Path(__file__).resolve().parents[1]
        candidate = root / 'build' / 'SS001_DIGITAL_DZ12_H30_OFFLINE.hex'
        stock, image = parse_hex(STOCK), parse_hex(candidate)
        backup = bytes(stock.get(i, 0xff) for i in range(0x4000))
        proposed = bytes(image.get(i, 0xff) for i in range(0x4000))
        def digest(data):
            return hashlib.sha256(data).hexdigest()
        def compare(before, after):
            return compare_readback(image, before, digest(before), after, digest(after))

        self.assertTrue(compare(backup, proposed)['readback_comparison_passed'])
        self.assertFalse(compare(backup, backup)['readback_comparison_passed'])
        preserved = bytearray(backup)
        preserved[0x3f80] ^= 1
        preserved = bytes(preserved)
        self.assertFalse(compare(preserved, proposed)['readback_comparison_passed'])
        after = bytearray(proposed)
        after[0x3f80] = preserved[0x3f80]
        self.assertTrue(compare(preserved, bytes(after))['readback_comparison_passed'])
        for address, category in ((0, 'application_mismatches'), (0x3800, 'application_mismatches'),
                                  (0x3fe8, 'reserved_partition_changes'), (0x3fff, 'reserved_partition_changes'),
                                  (0x3ff0, 'oem_counter_differences')):
            altered = bytearray(proposed)
            altered[address] ^= 1
            result = compare(backup, bytes(altered))
            self.assertEqual(result[category]['bytes'], 1)
            self.assertEqual(result['readback_comparison_passed'], address == 0x3ff0)
            self.assertFalse(result['physical_write_qualified'])
        with self.assertRaises(ValueError):
            compare_readback(image, backup, digest(backup), proposed, '0' * 64)
        with self.assertRaises(ValueError):
            compare(backup, proposed[:-1])

        with tempfile.TemporaryDirectory() as directory:
            before, after = Path(directory) / 'before.bin', Path(directory) / 'after.bin'
            before.write_bytes(backup)
            after.write_bytes(proposed)
            base = [sys.executable, str(root / 'verify_fixed_oem_profile.py'), str(candidate)]
            pre = ['--backup', str(before), '--backup-sha256', digest(backup)]
            post = ['--readback', str(after), '--readback-sha256', digest(proposed)]
            def run(*args):
                return subprocess.run(base + list(args), capture_output=True, text=True)
            result = run(*pre, *post)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)[0]['readback_comparison']['readback_comparison_passed'])
            self.assertEqual(run(*pre, *post[:-1], '0' * 64).returncode, 1)
            self.assertEqual(run(*post).returncode, 2)
            self.assertEqual(run(*pre[:-2]).returncode, 2)
            before.write_bytes(preserved)
            invalid_pre = pre[:-1] + [digest(preserved)]
            result = run(*invalid_pre)
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)[0]['backup_comparison']['backup_comparison_passed'])
            before.write_bytes(backup)
            after.write_bytes(backup)
            result = run(*pre, *post[:-1], digest(backup))
            self.assertEqual(result.returncode, 1)
            self.assertFalse(json.loads(result.stdout)[0]['readback_comparison']['readback_comparison_passed'])

    def test_full_backup_comparison_and_reserved_changes(self):
        stock = parse_hex(STOCK)
        candidate = Path(__file__).resolve().parents[1] / 'build' / 'SS001_DIGITAL_DZ12_H30_OFFLINE.hex'
        image = parse_hex(candidate)
        backup = bytes(stock.get(i, 0xff) for i in range(0x4000))
        def compare(data):
            return compare_backup(image, stock, data, hashlib.sha256(data).hexdigest())
        result = compare(backup)
        self.assertTrue(result['backup_comparison_passed'])
        self.assertEqual(result['intended_stock_to_profile_changes']['bytes'],
                         sum(stock[i] != image[i] for i in stock))
        self.assertEqual(result['reserved_partition_changes']['bytes'], 0)
        self.assertFalse(result['physical_write_qualified'])
        proposed = bytes(image.get(i, 0xff) for i in range(0x4000))
        self.assertEqual(verify(candidate)['ff_padded_transfer_sha256'], hashlib.sha256(proposed).hexdigest())
        self.assertEqual(compare(proposed)['intended_stock_to_profile_changes']['bytes'], 0)
        for address, category in ((0x0000, 'unexpected_application_changes'),
                                  (0x3800, 'unexpected_application_changes'),
                                  (0x3f80, 'reserved_partition_changes'),
                                  (0x3fe8, 'reserved_partition_changes'),
                                  (0x3fff, 'reserved_partition_changes'),
                                  (0x3ff0, 'oem_counter_differences')):
            with self.subTest(address=address):
                altered = bytearray(backup)
                altered[address] ^= 1
                result = compare(bytes(altered))
                self.assertEqual(result[category]['bytes'], 1)
                self.assertEqual(result[category]['first_addresses'], [f'0x{address:04X}'])
                self.assertEqual(result['backup_comparison_passed'], address == 0x3ff0)
        for data, digest in ((backup[:-1], hashlib.sha256(backup[:-1]).hexdigest()),
                             (backup, '0' * 64)):
            with self.assertRaises(ValueError):
                compare_backup(image, stock, data, digest)

    def test_published_profiles_are_reproducible(self):
        directory = Path(__file__).resolve().parents[1] / 'build'
        profiles = sorted(directory.glob('SS001_*_OFFLINE.hex'))
        self.assertGreaterEqual(len(profiles), 7)
        for candidate in profiles:
            with self.subTest(candidate=candidate.name):
                result = verify(candidate)
                self.assertTrue(result['offline_preflight_passed'])
                self.assertEqual(result['app_recorded_bytes'], 14230)
                self.assertEqual(result['added_bytes'], 0)
                self.assertEqual(result['removed_bytes'], 0)
                self.assertFalse(result['flash_ready'])

    def test_all_digital_timer_operands(self):
        source = Path.home() / 'OneDrive/Documents/ChatGPT/DAO 2'
        sys.path.insert(0, str(source))
        try:
            from build_oem_angular_experimental import atomic_timer_code
            operand = 0x2CB3 - 0x2C82
            for first, last in ((0, 0), (1, 30), (31, 255)):
                reference = atomic_timer_code('digital', first)
                for hold in range(first, last + 1):
                    with self.subTest(hold=hold):
                        code = atomic_timer_code('digital', hold)
                        self.assertEqual(len(code), 128)
                        self.assertEqual(code[operand], hold)
                        self.assertEqual(code[:operand] + code[operand + 1:],
                                         reference[:operand] + reference[operand + 1:])
            self.assertEqual(atomic_timer_code('digital', None), atomic_timer_code('digital', 10))
        finally:
            sys.path.remove(str(source))

    def test_reproduce_fixed_settings_and_exact_estimate(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'test_offline.hex'
            for options, expected_hold in (
                ({'mode': 'analog', 'gain': 10, 'reverse': True, 'deadzone_pulses': 50}, None),
                ({'mode': 'digital', 'deadzone_pulses': 0, 'hold_ticks': 255}, 255),
                ({'mode': 'digital', 'deadzone_pulses': 1, 'hold_ticks': 31}, 31),
                ({'mode': 'digital', 'deadzone_pulses': 12}, 10),
                ({'mode': 'digital', 'deadzone_pulses': 12, 'estimated_hold_ms':
                  SENSOR_FIRST_PERIOD_MS + NATIVE_REPEAT_PERIOD_MS / 2}, 1),
            ):
                with self.subTest(options=options):
                    report = build(output, **options)
                    result = verify(output)
                    self.assertEqual(result['effective_hold_ticks'], expected_hold)
                    self.assertEqual(result['profile'], report['profile'])
                    self.assertEqual(result['added_bytes'], 0)
                    self.assertFalse(result['flash_ready'])

    def test_reject_inconsistent_hex_and_sidecar(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'test_offline.hex'
            alternate = Path(directory) / 'alternate_offline.hex'
            report = build(output, mode='digital', deadzone_pulses=12, hold_ticks=31)
            original = output.read_bytes()
            sidecar = output.with_suffix('.json')
            build(alternate, mode='digital', deadzone_pulses=12, hold_ticks=32)
            output.write_bytes(alternate.read_bytes())
            with self.assertRaisesRegex(ValueError, 'fingerprint'):
                verify(output)
            # A self-consistent fingerprint alone cannot certify the settings.
            report['sha256'] = hashlib.sha256(output.read_bytes()).hexdigest()
            sidecar.write_text(json.dumps(report), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'fixed settings'):
                verify(output)
            output.write_bytes(original)
            report['sha256'] = hashlib.sha256(original).hexdigest()
            report['independent_rom_gate']['added_bytes'] = 1
            sidecar.write_text(json.dumps(report), encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'sidecar differs'):
                verify(output)
