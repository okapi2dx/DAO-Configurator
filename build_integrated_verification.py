"""Build and verify a comparison set of SS001 fixed-setting HEX candidates."""

import argparse
import json
from pathlib import Path
import tempfile

import build_oem_angular_experimental as angular
import build_oem_tt_profile as base


PROFILES = (
    ("SS001_VERIFY_ANALOG_2X_OEM_OFFLINE.hex", "analog", False, 2, None, None),
    ("SS001_VERIFY_ANALOG_2X_DZ12_OFFLINE.hex", "analog", False, 2, 12, None),
    ("SS001_VERIFY_DIGITAL_REVERSE_OEM_HOLD10_OFFLINE.hex", "digital", True, 1, None, 10),
    ("SS001_VERIFY_DIGITAL_REVERSE_DZ12_HOLD10_OFFLINE.hex", "digital", True, 1, 12, 10),
    ("SS001_VERIFY_DIGITAL_REVERSE_DZ12_HOLD20_OFFLINE.hex", "digital", True, 1, 12, 20),
)
STOCK = base.ROOT / "SS001_v1.23_stock.hex"
MANIFEST = "verification.json"
BOOT_TAG = 0x3FFE
OEM_BOOT_TAG_VALUE = 0x61
UPDATER_COUNTER = range(0x3FF0, 0x3FF3)
ANGULAR_PATCH = {0x19ED, 0x1A90} | {
    i for start, end in (*angular.GATE_RANGES, angular.TIMER_RANGE) for i in range(start, end)
}


def profile_specs(fixed_analog_axis):
    if not fixed_analog_axis:
        return PROFILES
    return tuple((name.replace("_ANALOG_", "_FIXED_ANALOG_"), mode, reverse, gain, deadzone, hold)
                 for name, mode, reverse, gain, deadzone, hold in PROFILES)


def candidates(directory, *, verify=False, compact_timer=False, fixed_analog_axis=False):
    stock_bytes = STOCK.read_bytes()
    stock = base.load_hex(STOCK)
    if base.digest(stock_bytes) != base.STOCK_HASH:
        raise ValueError("stock HEX fingerprint mismatch")
    entries = []
    images = []
    with tempfile.TemporaryDirectory() as temporary:
        staged = Path(temporary) / "profile_angular_experimental.hex"
        for name, mode, reverse, gain, deadzone, hold in profile_specs(fixed_analog_axis):
            fix_axis = fixed_analog_axis and mode == "analog"
            if deadzone is None:
                report = base.build(mode, reverse, gain, None, None, staged, hold_ticks=hold,
                                    fixed_analog_axis=fix_axis)
            else:
                report = angular.build(mode, reverse, gain, deadzone, staged, hold_ticks=hold,
                                       compact_timer=compact_timer, fixed_analog_axis=fix_axis)
            expected_hex = staged.read_bytes()
            candidate = directory / name
            if verify:
                if (candidate.read_bytes() != expected_hex
                        or json.loads(candidate.with_suffix(".json").read_text(encoding="utf-8")) != report):
                    raise ValueError(f"{name} differs from its fixed settings or report")
            else:
                base.publish_profile(candidate, expected_hex, report)

            image = base.load_hex(candidate)
            allowed = base.profile_patch_addresses(mode, hold, fixed_analog_axis=fix_axis)
            if deadzone is not None:
                allowed |= ANGULAR_PATCH
            if (image.keys() != stock.keys() or max(image) >= base.UPDATER_IMAGE_BYTES
                    or any(image[i] != stock[i] for i in stock if i not in allowed or i >= base.APP_END)
                    or base.updater_records(stock_bytes, image) != candidate.read_bytes()
                    or report["flash_ready"] is not False or report["hardware_validated"] is not False):
                raise ValueError(f"{name} exceeds its OEM patch or updater envelope")
            images.append(image)
            entries.append({"hex": name, "sha256": base.digest(expected_hex), "profile": report["profile"],
                            "changed_rom_bytes": sum(image[i] != stock[i] for i in stock),
                            "app_rom_bytes": sum(i < base.APP_END for i in image), "added_rom_bytes": 0})

    comparisons = []
    for control, variant, allowed in ((0, 1, ANGULAR_PATCH), (2, 3, ANGULAR_PATCH),
                                      (3, 4, {angular.TIMER_HOLD_ADDRESS})):
        changed = {i for i in stock if images[control][i] != images[variant][i]}
        if not changed or changed - allowed or (variant == 4 and changed != allowed):
            raise ValueError("comparison profiles differ outside the intended TT changes")
        comparisons.append({"control": entries[control]["hex"], "variant": entries[variant]["hex"],
                            "changed_ranges": base.ranges(sorted(changed))})
    manifest = {"stock_sha256": base.STOCK_HASH, "app_rom_limit_bytes": base.APP_END,
                "updater_window_bytes": base.UPDATER_IMAGE_BYTES, "profiles": entries,
                "comparisons": comparisons, "flash_ready": False, "hardware_validated": False}
    if compact_timer:
        manifest["angular_timer_revision"] = "compact"
    if fixed_analog_axis:
        manifest["fixed_analog_axis"] = True
    return manifest


def build(directory, *, compact_timer=False, fixed_analog_axis=False):
    directory = directory.resolve()
    if directory.exists():
        raise FileExistsError(f"output directory already exists: {directory}")
    directory.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=directory.parent) as temporary:
        staged = Path(temporary) / "candidates"
        staged.mkdir()
        manifest = candidates(staged, compact_timer=compact_timer, fixed_analog_axis=fixed_analog_axis)
        (staged / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        staged.rename(directory)
    return manifest


def verify_set(directory):
    stored = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
    if not isinstance(stored, dict):
        raise ValueError("verification manifest must be a JSON object")
    manifest = candidates(directory, verify=True, compact_timer=stored.get("angular_timer_revision") == "compact",
                          fixed_analog_axis=stored.get("fixed_analog_axis") is True)
    if stored != manifest:
        raise ValueError("verification manifest differs from the audited HEX files")
    return manifest


def compare_eeprom(directory, profile_name, backup_path, readback_path=None, *, backup_repeat=None,
                   fixed_analog_axis=False, restore_reference=None):
    """Compare complete EEPROM dumps for a previously audited verification set."""
    names = {profile[0] for profile in profile_specs(fixed_analog_axis)}
    if profile_name not in names and profile_name != STOCK.name:
        raise ValueError("select a profile from the audited verification set or the stock HEX")
    def padded_image(path):
        records = base.load_hex(path)
        return bytes(records.get(i, 255) for i in range(base.UPDATER_IMAGE_BYTES))

    expected = padded_image(STOCK if profile_name == STOCK.name else directory / profile_name)
    if restore_reference is not None and (profile_name != STOCK.name or readback_path is None):
        raise ValueError("restore reference requires the stock target and a readback")

    def read_dump(path):
        data = path.read_bytes()
        if len(data) != base.UPDATER_IMAGE_BYTES:
            raise ValueError(f"{path.name} must contain exactly 16384 bytes")
        return data

    backup = read_dump(backup_path)
    repeat_matches = None
    if backup_repeat is not None:
        if backup_repeat.samefile(backup_path):
            raise ValueError("repeat backup must be a separate dump file")
        repeat_matches = read_dump(backup_repeat) == backup
    app = backup[:base.APP_END]
    if app == padded_image(STOCK)[:base.APP_END]:
        baseline = STOCK.name
    else:
        baseline = None
        for name in sorted(names):
            if app == padded_image(directory / name)[:base.APP_END]:
                baseline = name
                break

    # The OEM updater may replace its counter. An OEM boot can write the tag.
    excluded = {*UPDATER_COUNTER, BOOT_TAG}
    reserved = range(base.APP_END, base.UPDATER_IMAGE_BYTES)
    valid_boot_tags = (expected[BOOT_TAG], OEM_BOOT_TAG_VALUE)
    backup_reserved_changes = [i for i in reserved if i not in excluded and backup[i] != expected[i]]
    # A single dump cannot establish that the original EEPROM was read reliably.
    backup_passed = bool(baseline and not backup_reserved_changes and backup[BOOT_TAG] in valid_boot_tags
                         and repeat_matches is True)
    result = {"target": profile_name, "backup_sha256": base.digest(backup), "backup_baseline": baseline,
              "backup_reserved_overwrite_ranges": base.ranges(backup_reserved_changes),
              "backup_boot_tag": backup[BOOT_TAG], "backup_comparison_passed": backup_passed,
              "repeat_backup_provided": backup_repeat is not None}
    if backup_repeat is not None:
        result["repeat_backup_matches"] = repeat_matches
    if readback_path is not None:
        if readback_path.samefile(backup_path) or (backup_repeat is not None and readback_path.samefile(backup_repeat)):
            raise ValueError("readback must be a separate dump from the backups")
        readback = read_dump(readback_path)
        app_differences = [i for i in range(base.APP_END) if readback[i] != expected[i]]
        reserved_differences = [i for i in reserved if i not in excluded and readback[i] != backup[i]]
        boot_tag_matches = readback[BOOT_TAG] in valid_boot_tags
        result.update(readback_sha256=base.digest(readback), application_mismatches=base.ranges(app_differences),
                      reserved_mismatches=base.ranges(reserved_differences),
                      counter_before=backup[UPDATER_COUNTER.start:UPDATER_COUNTER.stop].hex(),
                      counter_after=readback[UPDATER_COUNTER.start:UPDATER_COUNTER.stop].hex(),
                      boot_tag_after=readback[BOOT_TAG], boot_tag_matches_oem_model=boot_tag_matches,
                      readback_comparison_passed=(backup_passed and not app_differences
                                                  and not reserved_differences and boot_tag_matches))
        if restore_reference is not None:
            if any(restore_reference.samefile(path) for path in (backup_path, backup_repeat, readback_path)
                   if path is not None):
                raise ValueError("restore reference must be separate from the current dumps")
            original = read_dump(restore_reference)
            differences = [i for i in range(base.UPDATER_IMAGE_BYTES) if original[i] != readback[i]]
            result.update(restore_reference_sha256=base.digest(original),
                          restore_reference_mismatches=base.ranges(differences),
                          exact_original_restored=not differences)
            result["readback_comparison_passed"] &= not differences
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify", action="store_true", help="Audit an existing set without writing to it")
    parser.add_argument("--compact-timer", action="store_true", help="Build with the compact angular Timer0 ISR")
    parser.add_argument("--fixed-analog-axis", action="store_true", help="Fix TT analog output independently of OEM USB mode")
    parser.add_argument("--profile", help="Target HEX in the set, or the stock HEX name for restoration verification")
    parser.add_argument("--backup", type=Path, help="Full 16 KiB EEPROM dump from before the update")
    parser.add_argument("--backup-repeat", type=Path, help="Independent repeat of the pre-update EEPROM dump")
    parser.add_argument("--readback", type=Path, help="Full 16 KiB EEPROM dump from after the update")
    parser.add_argument("--cold-readback", type=Path, help="A separate readback after a full power cycle")
    parser.add_argument("--restore-reference", type=Path, help="Original 16 KiB dump for exact stock restoration comparison")
    args = parser.parse_args()
    if (args.compact_timer or args.fixed_analog_axis) and args.verify:
        parser.error("--verify uses the build options recorded in the manifest")
    if (args.profile or args.backup or args.readback or args.backup_repeat or args.cold_readback) and not (
            args.verify and args.profile and args.backup):
        parser.error("EEPROM comparison requires --verify, --profile and --backup")
    if args.cold_readback and not args.readback:
        parser.error("--cold-readback requires the immediate --readback")
    if args.restore_reference and (args.profile != STOCK.name or not args.readback):
        parser.error("--restore-reference requires the stock --profile and --readback")
    comparisons = []
    try:
        if args.verify:
            manifest = verify_set(args.directory)
        else:
            manifest = build(args.directory, compact_timer=args.compact_timer, fixed_analog_axis=args.fixed_analog_axis)
        if args.backup:
            for stage, dump in (("eeprom_comparison", args.readback), ("cold_eeprom_comparison", args.cold_readback)):
                if stage == "cold_eeprom_comparison" and dump is None:
                    continue
                if stage == "cold_eeprom_comparison" and dump.samefile(args.readback):
                    raise ValueError("cold readback must be a separate dump file")
                comparison = compare_eeprom(args.directory, args.profile, args.backup, dump,
                                            backup_repeat=args.backup_repeat,
                                            fixed_analog_axis=manifest.get("fixed_analog_axis") is True,
                                            restore_reference=args.restore_reference)
                manifest[stage] = comparison
                comparisons.append(comparison)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"verification set FAILED: {exc}\n")
    print(json.dumps(manifest, indent=2))
    if any(not (comparison["backup_comparison_passed"] and comparison.get("readback_comparison_passed", True))
           for comparison in comparisons):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
