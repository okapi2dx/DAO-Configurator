from decimal import Decimal
import json
from pathlib import Path
import tempfile
import unittest

from build_fixed_oem_profile import (build, estimate_native_hold_ticks,
    SENSOR_FIRST_PERIOD_MS, NATIVE_REPEAT_PERIOD_MS)
from rom_gate import parse_hex, STOCK


class FixedOEMProfile(unittest.TestCase):
    def test_native_hold_estimate(self):
        for value, threshold in ((0, 0), (4, 0), (12, 0), (13, 1), (20, 1),
                                 (28, 1), (30, 2), (36, 2)):
            with self.subTest(value=value):
                ticks, estimated = estimate_native_hold_ticks(value)
                self.assertEqual(ticks, threshold)
                self.assertAlmostEqual(estimated, float(SENSOR_FIRST_PERIOD_MS + threshold * NATIVE_REPEAT_PERIOD_MS))
        maximum = SENSOR_FIRST_PERIOD_MS + 255 * NATIVE_REPEAT_PERIOD_MS
        self.assertEqual(estimate_native_hold_ticks(maximum)[0], 255)
        for invalid in (-1, 'NaN', 'Infinity', 'invalid', maximum + Decimal('0.001')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                estimate_native_hold_ticks(invalid)

    def test_emitted_estimate_and_native_reload(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'estimate_offline.hex'
            report = build(output, mode='digital', deadzone_pulses=12, estimated_hold_ms=30)
            image = parse_hex(output)
            stock = parse_hex(STOCK)
            self.assertEqual(image[0x2CB3], 2)
            self.assertEqual(image[0x2C9A], 31)
            self.assertEqual(image.keys(), stock.keys())
            self.assertEqual(bytes(image[i] for i in range(0x19D4, 0x19DA)), bytes.fromhex('758ce0758ac0'))
            self.assertEqual(bytes(image[i] for i in range(0x2C90, 0x2C93)), bytes.fromhex('758a00'))
            self.assertIn(bytes.fromhex('758c8380'), bytes(image[i] for i in range(0x2C82, 0x2D02)))
            self.assertEqual(report, json.loads(output.with_suffix('.json').read_text(encoding='utf-8')))
            self.assertFalse(report['estimated_hold_timing']['physical_timing_qualified'])
            self.assertFalse(report['flash_ready'])
            self.assertEqual(report['independent_rom_gate']['added_bytes'], 0)

    def test_angular_hold_interaction_is_reported(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'test_offline.hex'
            for hold in (None, 0, 1, 2, 10, 30, 31, 32, 255):
                with self.subTest(hold=hold):
                    report = build(output, mode='digital', deadzone_pulses=12, hold_ticks=hold)
                    interaction = report['angular_hold_interaction']
                    self.assertEqual(interaction['hold_threshold_ticks'], 10 if hold is None else hold)
                    self.assertEqual(interaction['independent_zero_hold_release'], hold == 0)
                    self.assertTrue(interaction['independent_hold_release'])
                    self.assertEqual(interaction['angular_idle_threshold_ticks'], 31)
                    self.assertEqual(interaction['zero_hold_conflict'], False if hold == 0 else None)
                    self.assertFalse(interaction['physical_timing_qualified'])
                    self.assertFalse(report['flash_ready'])
                    self.assertEqual(report, json.loads(output.with_suffix('.json').read_text(encoding='utf-8')))
            report = build(output, mode='digital', deadzone_pulses=0, hold_ticks=0)
            self.assertNotIn('angular_hold_interaction', report)

    def test_invalid_config_and_unchanged_outputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'test_offline.hex'
            output.write_bytes(b'old')
            for options in ({'mode':'digital','gain':2}, {'mode':'analog','hold_ticks':1},
                            {'mode':'digital','hold_ticks':True}, {'mode':'digital','reverse':1},
                            {'mode':'analog','deadzone_pulses':-1}, {'mode':'digital','estimated_hold_ms':1,'hold_ticks':0}):
                with self.subTest(options=options), self.assertRaises(ValueError):
                    build(output, **options)
                self.assertEqual(output.read_bytes(), b'old')
                self.assertFalse(output.with_suffix('.json').exists())

    def test_native_reversal_without_experimental_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'native_offline.hex'
            report = build(output, mode='analog', gain=5, reverse=True, reversal_pulses=12)
            image, stock = parse_hex(output), parse_hex(STOCK)
            self.assertEqual(image[0x19FC], 12)
            self.assertEqual(image[0x1A9B], 12)
            self.assertEqual(image.keys(), stock.keys())
            self.assertEqual(report['independent_rom_gate']['added_bytes'], 0)
            for start, end in ((0x19A8, 0x1A13), (0x1A31, 0x1AB3)):
                self.assertTrue(all(image[i] == stock[i] for i in range(start, end) if i not in (0x19FC, 0x1A9B)))
            with self.assertRaises(ValueError):
                build(output, mode='analog', deadzone_pulses=12, reversal_pulses=12)

    def test_zero_deadzone_uses_native_first_pulse(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / 'zero_offline.hex'
            native = Path(tmp) / 'native_offline.hex'
            for mode, gain, reverse in (('analog', 1, False), ('analog', 10, True),
                                         ('digital', 1, False), ('digital', 1, True)):
                with self.subTest(mode=mode, gain=gain, reverse=reverse):
                    report = build(output, mode=mode, gain=gain, reverse=reverse, deadzone_pulses=0)
                    build(native, mode=mode, gain=gain, reverse=reverse, reversal_pulses=1)
                    self.assertEqual(output.read_bytes(), native.read_bytes())
                    self.assertEqual(report['profile']['deadzone_pulses'], 0)
                    self.assertEqual(report['profile']['reversal_pulses'], 1)
                    self.assertEqual(report['independent_rom_gate']['added_bytes'], 0)
                    self.assertNotIn('angular_gate_experimental', report)
