"""Regenerate all audited, build-time fixed OEM turntable HEX profiles."""

import argparse
import json
import os
from pathlib import Path
import tempfile

from build_oem_tt_profile import (APP_END, profile_patch_addresses, PROFILES, ROOT,
                                  STOCK_HASH, build, digest, stock_usb_paths_preserved,
                                  stock_i2c_update_entry_preserved, stock_tt_isr_paths_preserved,
                                  stock_tt_timer_paths_preserved)
from verify_oem_integration import load_hex


UPDATER_IMAGE_BYTES = 0x4000


def publish_bytes(target: Path, content: bytes) -> None:
    """Replace one published file without exposing partially copied bytes."""
    with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as temporary:
        pending = Path(temporary.name)
    try:
        pending.write_bytes(content)
        os.replace(pending, target)
    finally:
        pending.unlink(missing_ok=True)


def build_all(output_directory: Path) -> list[dict]:
    results = []
    stock_path = ROOT / "SS001_v1.23_stock.hex"
    stock_bytes = stock_path.read_bytes()
    if digest(stock_bytes) != STOCK_HASH:
        raise ValueError("stock HEX fingerprint mismatch")
    stock_image = load_hex(stock_path)
    if not stock_image or max(stock_image) >= UPDATER_IMAGE_BYTES:
        raise ValueError("OEM image exceeds 16KiB updater transfer window")
    stock_records = stock_bytes.splitlines(keepends=True)
    output_directory.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as directory:
        staged_directory = Path(directory)
        for mode, reverse, gain in PROFILES:
            direction = "REVERSE" if reverse else "NORMAL"
            name = f"SS001_FIXED_{mode.upper()}_{direction}_{gain}X_OFFLINE.hex"
            staged = staged_directory / name
            report = build(mode, reverse, gain, None, None, staged)
            if report["additional_recorded_bytes"] != 0:
                raise ValueError(f"unexpected ROM growth in {name}")
            # Validate the staged pair before publishing any profile. A stale,
            # truncated, or mismatched sidecar must not accompany an updater HEX.
            staged_report = json.loads(staged.with_suffix(".json").read_text(encoding="utf-8"))
            staged_bytes = staged.read_bytes()
            staged_image = load_hex(staged)
            staged_records = staged_bytes.splitlines(keepends=True)
            record_layout_matches = (len(staged_records) == len(stock_records)
                                     and all(
                                         original[:9] == candidate[:9]
                                         and original[len(original.rstrip(b"\r\n")):] ==
                                         candidate[len(candidate.rstrip(b"\r\n")):]
                                         for original, candidate in zip(stock_records, staged_records)))
            changed = {address for address in stock_image
                       if staged_image.get(address) != stock_image[address]}
            if (digest(staged_bytes) != report["sha256"]
                    or staged_report != report
                    or staged_image.keys() != stock_image.keys()
                    or not staged_image or max(staged_image) >= UPDATER_IMAGE_BYTES
                    or changed - profile_patch_addresses(mode)
                    or not stock_usb_paths_preserved(stock_image, staged_image)
                    or not stock_i2c_update_entry_preserved(stock_image, staged_image)
                    or not stock_tt_isr_paths_preserved(stock_image, staged_image)
                    or not stock_tt_timer_paths_preserved(stock_image, staged_image, mode)
                    or any(address >= APP_END for address in changed)
                    or len(staged_bytes) != len(stock_bytes)
                    or not record_layout_matches
                    or staged_report["flash_ready"] is not False
                    or staged_report["hardware_validated"] is not False):
                raise ValueError(f"staged HEX/JSON integrity mismatch in {name}")
            results.append({"file": str(output_directory / name), "sha256": report["sha256"],
                            "additional_rom_bytes": report["additional_recorded_bytes"],
                            "flash_ready": report["flash_ready"]})
        replacements = []
        for report in results:
            destination = Path(report["file"])
            for suffix in (".hex", ".json"):
                target = destination.with_suffix(suffix)
                replacements.append((target, (staged_directory / (destination.stem + suffix)).read_bytes()))
        originals = {target: target.read_bytes() if target.exists() else None
                     for target, _ in replacements}
        published = []
        try:
            for target, content in replacements:
                # A replacement may complete before its caller observes an I/O
                # error. Include the attempted target in rollback either way.
                published.append(target)
                publish_bytes(target, content)
        except Exception:
            rollback_errors = []
            for target in reversed(published):
                try:
                    previous = originals[target]
                    if previous is None:
                        target.unlink(missing_ok=True)
                    else:
                        publish_bytes(target, previous)
                except OSError as exc:
                    rollback_errors.append(f"{target.name}: {exc}")
            if rollback_errors:
                raise RuntimeError("profile publication failed; rollback also failed for "
                                   + ", ".join(rollback_errors))
            raise
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    print(json.dumps(build_all(args.output_dir), indent=2))


if __name__ == "__main__":
    main()
