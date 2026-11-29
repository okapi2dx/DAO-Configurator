"""Read-only reproducibility preflight for arbitrary fixed OEM HEX profiles."""
import argparse
import hashlib
import json
from pathlib import Path
import tempfile

from build_fixed_oem_profile import build
from rom_gate import audit, parse_hex, STOCK


def validate_dump(data, expected_sha256, label):
    if (len(data) != 0x4000 or not isinstance(expected_sha256, str)
            or hashlib.sha256(data).hexdigest() != expected_sha256.lower()):
        raise ValueError(f'{label} must be a complete 16KiB image with matching SHA256')


def summarize(addresses):
    return {'bytes': len(addresses), 'first_addresses': [f'0x{x:04X}' for x in addresses[:16]]}


def compare_backup(image, stock, backup, expected_sha256, previous_image=None):
    """Compare a complete, independently fingerprinted EEPROM dump offline."""
    validate_dump(backup, expected_sha256, 'backup')
    app = backup[:0x3F40]
    def matches(reference):
        return app == bytes(reference.get(i, 0xFF) for i in range(0x3F40))

    if matches(image):
        baseline = 'target_profile'
    elif matches(stock):
        baseline = 'stock'
    elif previous_image is not None and matches(previous_image):
        baseline = 'verified_previous_profile'
    else:
        baseline = 'unrecognized_or_partial_application'
    reference = previous_image if baseline == 'verified_previous_profile' else stock
    intended = []
    unexpected_app = []
    reserved = []
    counter = []
    for address, previous in enumerate(backup):
        original = reference.get(address, 0xFF)
        proposed = image.get(address, 0xFF)
        if previous == proposed:
            continue
        if 0x3FF0 <= address < 0x3FF3:
            counter.append(address)
        elif address >= 0x3F40:
            reserved.append(address)
        elif address in stock and original != proposed and previous == original:
            intended.append(address)
        else:
            unexpected_app.append(address)

    return {
        'backup_sha256': expected_sha256.lower(),
        'application_baseline': baseline,
        'intended_stock_to_profile_changes': summarize(intended if baseline != 'verified_previous_profile' else []),
        'intended_previous_profile_changes': summarize(intended if baseline == 'verified_previous_profile' else []),
        'unexpected_application_changes': summarize(unexpected_app),
        'reserved_partition_changes': summarize(reserved),
        'oem_counter_differences': summarize(counter),
        'backup_comparison_passed': not unexpected_app and not reserved and baseline != 'unrecognized_or_partial_application',
        'physical_write_qualified': False,
    }


def compare_readback(image, backup, backup_sha256, readback, readback_sha256):
    """Require the nominal application image and preservation of reserved data."""
    validate_dump(backup, backup_sha256, 'backup')
    validate_dump(readback, readback_sha256, 'readback')
    application = [i for i in range(0x3F40) if readback[i] != image.get(i, 0xFF)]
    reserved = [i for i in range(0x3F40, 0x4000)
                if not 0x3FF0 <= i < 0x3FF3 and readback[i] != backup[i]]
    counter = [i for i in range(0x3FF0, 0x3FF3) if readback[i] != backup[i]]
    return {
        'backup_sha256': backup_sha256.lower(),
        'readback_sha256': readback_sha256.lower(),
        'application_mismatches': summarize(application),
        'reserved_partition_changes': summarize(reserved),
        'oem_counter_differences': summarize(counter),
        'readback_comparison_passed': not application and not reserved,
        'physical_write_qualified': False,
    }


def verify(candidate):
    candidate = Path(candidate).resolve()
    report = json.loads(candidate.with_suffix('.json').read_text(encoding='utf-8'))
    profile = report['profile']
    gate = audit(candidate)
    image = parse_hex(candidate)
    stock = parse_hex(STOCK)
    if (not gate['pass'] or image.keys() != stock.keys()
            or report['sha256'] != gate['candidate_sha256']
            or report['flash_ready'] is not False or report['hardware_validated'] is not False):
        raise ValueError('fixed profile failed ROM or fingerprint preflight')

    options = dict(mode=profile['mode'], gain=profile['gain'], reverse=profile['reverse'])
    if 'deadzone_pulses' in profile:
        options['deadzone_pulses'] = profile['deadzone_pulses']
    elif 'reversal_pulses' in profile:
        options['reversal_pulses'] = profile['reversal_pulses']
    if 'estimated_hold_timing' in report:
        timing = report['estimated_hold_timing']
        options['estimated_hold_ms'] = timing.get('requested_ms_decimal', timing['requested_ms'])
    elif profile['hold_ticks'] != 'OEM unchanged':
        options['hold_ticks'] = profile['hold_ticks']

    with tempfile.TemporaryDirectory() as directory:
        rebuilt = Path(directory) / candidate.name
        expected = build(rebuilt, **options)
        if candidate.read_bytes() != rebuilt.read_bytes():
            raise ValueError('HEX differs from the fixed settings in its sidecar')
        # A HEX/JSON pair can be moved together without changing its contents.
        expected['independent_rom_gate']['candidate'] = report['independent_rom_gate']['candidate']
        if expected != report:
            differing = sorted(key for key in expected.keys() | report.keys()
                               if key not in expected or key not in report or expected[key] != report[key])
            raise ValueError(f'fixed profile sidecar differs from the reproduced report: {", ".join(differing)}')

    angular = profile.get('deadzone_pulses', 0) > 0
    return {
        'candidate': str(candidate), 'offline_preflight_passed': True,
        'sha256': gate['candidate_sha256'], 'profile': profile,
        'effective_hold_ticks': image[0x2CB3 if angular else 0x2CB1] if profile['mode'] == 'digital' else None,
        'app_recorded_bytes': gate['candidate_explicit_bytes_below_limit'],
        'app_unrecorded_bytes': gate['app_unrecorded_bytes'],
        'added_bytes': gate['added_bytes'], 'removed_bytes': gate['removed_bytes'],
        'nominal_transfer_bytes': 0x4000,
        'ff_padded_transfer_sha256': hashlib.sha256(bytes(image.get(i, 0xFF) for i in range(0x4000))).hexdigest(),
        'hardware_validated': False, 'flash_ready': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('candidates', nargs='+', type=Path)
    parser.add_argument('--backup', type=Path, help='Optional full 16KiB EEPROM readback binary')
    parser.add_argument('--backup-sha256', help='Independently recorded SHA256 for the backup')
    parser.add_argument('--previous-profile', type=Path, help='Previously installed, independently verified fixed HEX/JSON pair')
    parser.add_argument('--readback', type=Path, help='Optional complete post-write EEPROM binary')
    parser.add_argument('--readback-sha256', help='Independently recorded SHA256 for the readback')
    args = parser.parse_args()
    if bool(args.backup) != bool(args.backup_sha256):
        parser.error('--backup and --backup-sha256 must be supplied together')
    if bool(args.readback) != bool(args.readback_sha256):
        parser.error('--readback and --readback-sha256 must be supplied together')
    if args.readback and (not args.backup or len(args.candidates) != 1):
        parser.error('--readback requires a backup and exactly one candidate')
    if args.previous_profile and not args.backup:
        parser.error('--previous-profile requires a backup')
    try:
        results = [verify(candidate) for candidate in args.candidates]
        if args.backup:
            backup = args.backup.read_bytes()
            stock = parse_hex(STOCK)
            previous_image = None
            if args.previous_profile:
                previous_report = verify(args.previous_profile)
                previous_image = parse_hex(args.previous_profile)
            for candidate, result in zip(args.candidates, results):
                result['backup_comparison'] = compare_backup(
                    parse_hex(candidate), stock, backup, args.backup_sha256, previous_image)
                if args.previous_profile:
                    result['backup_comparison']['verified_previous_profile_sha256'] = previous_report['sha256']
            if args.readback:
                results[0]['readback_comparison'] = compare_readback(
                    parse_hex(args.candidates[0]), backup, args.backup_sha256,
                    args.readback.read_bytes(), args.readback_sha256)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.exit(1, f'preflight FAILED: {exc}\n')
    print(json.dumps(results, indent=2))
    if any(not result.get('backup_comparison', {}).get('backup_comparison_passed', True) for result in results):
        parser.exit(1, 'preflight FAILED: unrecognized application baseline or unexpected backup differences\n')
    if any(not result.get('readback_comparison', {}).get('readback_comparison_passed', True) for result in results):
        parser.exit(1, 'preflight FAILED: application or reserved readback mismatch\n')
