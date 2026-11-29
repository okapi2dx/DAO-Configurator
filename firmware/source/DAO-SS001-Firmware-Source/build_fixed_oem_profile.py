"""Generate an offline fixed profile using the existing OEM in-place builders."""
import argparse
import json
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
import subprocess
import sys
import tempfile

from rom_gate import STOCK, audit, parse_hex
from build_offline_overlay import audit_updater_records


DIAGNOSTIC_PERIOD_MS = Decimal('0.8010641208541572')
SENSOR_FIRST_PERIOD_MS = DIAGNOSTIC_PERIOD_MS * 5
NATIVE_REPEAT_PERIOD_MS = DIAGNOSTIC_PERIOD_MS * 20


def estimate_native_hold_ticks(hold_ms):
    """Estimate C1-set release after sensor reload E0C0 and N repeats of 8300."""
    try:
        value = Decimal(str(hold_ms))
    except InvalidOperation as exc:
        raise ValueError('hold duration must be numeric') from exc
    if not value.is_finite() or value < 0:
        raise ValueError('hold duration must be finite and nonnegative')
    maximum = SENSOR_FIRST_PERIOD_MS + 255 * NATIVE_REPEAT_PERIOD_MS
    if value > maximum:
        raise ValueError('hold duration exceeds native timer range')
    ticks = max(0, int(((value - SENSOR_FIRST_PERIOD_MS) / NATIVE_REPEAT_PERIOD_MS)
                       .to_integral_value(rounding=ROUND_HALF_UP)))
    return ticks, float(SENSOR_FIRST_PERIOD_MS + ticks * NATIVE_REPEAT_PERIOD_MS)


def build(destination, *, mode, gain=1, reverse=False, deadzone_pulses=None, hold_ticks=None, estimated_hold_ms=None, reversal_pulses=None):
    if mode not in ('analog', 'digital') or type(gain) is not int or not 1 <= gain <= 10:
        raise ValueError('invalid mode or gain')
    if mode == 'digital' and gain != 1:
        raise ValueError('digital mode requires gain 1')
    if type(reverse) is not bool:
        raise ValueError('reverse must be boolean')
    if deadzone_pulses is not None and (type(deadzone_pulses) is not int or not 0 <= deadzone_pulses <= 50):
        raise ValueError('deadzone must be 0..50 pulses')
    if hold_ticks is not None and (mode != 'digital' or type(hold_ticks) is not int or not 0 <= hold_ticks <= 255):
        raise ValueError('hold ticks must be digital mode and 0..255')
    if reversal_pulses is not None and (type(reversal_pulses) is not int or not 1 <= reversal_pulses <= 254 or deadzone_pulses is not None):
        raise ValueError('OEM reversal pulses must be 1..254 and cannot combine with experimental deadzone')
    timing = None
    if estimated_hold_ms is not None:
        if mode != 'digital' or hold_ticks is not None:
            raise ValueError('estimated hold ms requires digital mode and no explicit ticks')
        hold_ticks, achieved = estimate_native_hold_ticks(estimated_hold_ms)
        timing = {'requested_ms': float(estimated_hold_ms), 'estimated_ms': achieved,
                  'sensor_first_period_ms_estimate': float(SENSOR_FIRST_PERIOD_MS),
                  'native_period_ms_estimate': float(NATIVE_REPEAT_PERIOD_MS),
                  'sensor_reload': '0xE0C0', 'irq_reload': '0x8300',
                  'physical_timing_qualified': False, 'release_threshold_ticks': hold_ticks,
                  'scope': 'C1-set branch from last sensor reload; diagnostic clock estimate, IRQ latency, rearm and early stop unqualified; zero request still has first timer delay'}
        # Preserve sub-float precision when it could affect a reproducible build.
        if Decimal(str(timing['requested_ms'])) != Decimal(str(estimated_hold_ms)):
            timing['requested_ms_decimal'] = str(estimated_hold_ms)
    destination = Path(destination).resolve()
    if destination == STOCK.resolve() or not destination.name.lower().endswith('_offline.hex'):
        raise ValueError('use a separate *_offline.hex output')
    source = Path(__file__).resolve().parent
    if destination == STOCK.resolve():
        raise ValueError('cannot overwrite stock')
    deadzone_disabled = deadzone_pulses == 0
    if deadzone_disabled:
        # The OEM threshold of one accepts the first qualified sensor pulse
        # in either direction, avoiding the experimental signed counter gate.
        reversal_pulses = 1
    angular = deadzone_pulses is not None and not deadzone_disabled
    script = source / ('build_oem_angular_experimental.py' if angular else 'build_oem_tt_profile.py')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        staged = Path(tmp) / ('profile_angular_experimental.hex' if angular else 'profile.hex')
        command = [sys.executable, str(script), '--mode', mode, '--gain', str(gain), '--output', str(staged)]
        if reverse:
            command.append('--reverse')
        if angular:
            command.extend(('--deadzone-pulses', str(deadzone_pulses)))
        if reversal_pulses is not None:
            command.extend(('--reversal-pulses', str(reversal_pulses)))
        if hold_ticks is not None:
            command.extend(('--hold-ticks', str(hold_ticks)))
        subprocess.run(command, check=True, capture_output=True, text=True)
        report = json.loads(staged.with_suffix('.json').read_text(encoding='utf-8'))
        image = parse_hex(staged)
        gate = audit(staged)
        stock = parse_hex(STOCK)
        if not gate['pass'] or image.keys() != stock.keys() or report['flash_ready']:
            raise ValueError('OEM profile failed offline gate')
        if report['sha256'] != gate['candidate_sha256'] or report['stock_sha256'] != gate['stock_sha256']:
            raise ValueError('OEM report hash mismatch')
        profile = report['profile']
        if (profile['mode'], profile['gain'], profile['reverse'], profile['hold_ticks']) != (
                mode, gain, reverse, hold_ticks if hold_ticks is not None else 'OEM unchanged'):
            raise ValueError('OEM report profile mismatch')
        if angular and profile.get('deadzone_pulses') != deadzone_pulses:
            raise ValueError('OEM report deadzone mismatch')
        allowed = set(range(0x1A13, 0x1A31)) | set(range(0x1AB3, 0x1AD1))
        if angular:
            allowed.update(range(0x2C82, 0x2D02))
            allowed |= {0x19ED, 0x1A90} | set(range(0x19F2, 0x1A15)) | set(range(0x1A95, 0x1AB5))
        if reversal_pulses is not None:
            allowed |= {0x19FC, 0x1A9B}
            if any(image[i] != reversal_pulses for i in (0x19FC, 0x1A9B)):
                raise ValueError('OEM reversal threshold mismatch')
        if mode == 'digital':
            allowed.update(range(0x2CE8, 0x2CEB))
        if hold_ticks is not None:
            operand = 0x2CB3 if angular else 0x2CB1
            allowed.add(operand)
            if image[operand] != hold_ticks:
                raise ValueError('OEM release threshold mismatch')
        if any(image[i] != stock[i] for i in stock.keys() - allowed):
            raise ValueError('unexpected OEM modification outside selected TT patch ranges')
        audit_updater_records(staged.read_text(encoding='ascii').splitlines(), image)
        report['independent_rom_gate'] = gate
        report['independent_rom_gate']['candidate'] = str(destination)
        report['flash_ready'] = False
        if angular:
            sys.path.insert(0, str(source))
            try:
                from build_oem_angular_experimental import atomic_timer_code
                expected_timer = atomic_timer_code(mode, hold_ticks)
            finally:
                sys.path.remove(str(source))
            if bytes(image[i] for i in range(0x2C82, 0x2D02)) != expected_timer:
                raise ValueError('unexpected atomic Timer0 instruction sequence')
            report['angular_gate_timer0_atomic_reset_qualified'] = False
            if mode == 'digital':
                effective_hold = image[0x2CB3]
                report['angular_hold_interaction'] = {
                    'shared_timer0': True,
                    'hold_threshold_ticks': effective_hold,
                    'physical_timing_qualified': False,
                    'zero_hold_conflict': False if effective_hold == 0 else None,
                    'independent_zero_hold_release': effective_hold == 0,
                    'independent_hold_release': True,
                    'angular_idle_threshold_ticks': 31,
                    'stale_expiry_guard': 'TR0 set and TH0 >= 0xE0; assumes a genuine overflow is serviced before 57344 timer counts',
                    'scope': 'C1-set releases output at the fixed hold threshold; angular idle state resets at count 31'
                }
        if deadzone_disabled:
            report['profile']['deadzone'] = 'disabled on qualified OEM sensor pulses'
            report['profile']['deadzone_pulses'] = 0
        if timing is not None:
            report['estimated_hold_timing'] = timing
        # Reuse the OEM builder's paired publication and rollback implementation.
        sys.path.insert(0, str(source))
        try:
            from build_oem_tt_profile import publish_profile
            publish_profile(destination, staged.read_bytes(), report)
        finally:
            sys.path.remove(str(source))
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--mode', choices=('analog', 'digital'), required=True)
    parser.add_argument('--gain', type=int, choices=range(1, 11), default=1)
    parser.add_argument('--reverse', action='store_true')
    parser.add_argument('--deadzone-pulses', type=int, choices=range(51), help='0 uses native first-qualified-pulse path; 1..50 experimental signed pulse gate')
    parser.add_argument('--reversal-pulses', type=int, choices=range(1, 255))
    parser.add_argument('--hold-ticks', type=int, choices=range(256))
    parser.add_argument('--estimated-hold-ms', type=Decimal, help='Experimental native-period estimate; not calibrated production timing')
    args = parser.parse_args()
    print(json.dumps(build(args.destination, mode=args.mode, gain=args.gain, reverse=args.reverse,
                           deadzone_pulses=args.deadzone_pulses, hold_ticks=args.hold_ticks,
                           estimated_hold_ms=args.estimated_hold_ms, reversal_pulses=args.reversal_pulses), indent=2))
