"""Read-only preflight for the build-time fixed SS001 OEM HEX profiles.

This verifies offline artifacts only. It does not access USB or certify flash.
"""

import argparse
import json
import tempfile
from pathlib import Path

from build_oem_tt_profile import (APP_END, profile_patch_addresses, PROFILES, ROOT,
                                  STOCK_HASH, build, digest, stock_usb_paths_preserved,
                                  stock_i2c_update_entry_preserved, stock_tt_isr_paths_preserved,
                                  stock_tt_timer_paths_preserved)
from verify_oem_integration import load_hex


UPDATER_IMAGE_BYTES = 0x4000


def verify(directory: Path, selected_profile: str | None = None) -> list[dict]:
    names = {
        f"SS001_FIXED_{mode.upper()}_{'REVERSE' if reverse else 'NORMAL'}_{gain}X_OFFLINE.hex"
        for mode, reverse, gain in PROFILES
    }
    if selected_profile is not None and selected_profile not in names:
        raise ValueError(f"unknown audited profile: {selected_profile}")
    stock_path = ROOT / "SS001_v1.23_stock.hex"
    stock_bytes = stock_path.read_bytes()
    if digest(stock_bytes) != STOCK_HASH:
        raise ValueError("stock HEX fingerprint mismatch")
    stock_image = load_hex(stock_path)
    if not stock_image or max(stock_image) >= UPDATER_IMAGE_BYTES:
        raise ValueError("OEM image exceeds 16KiB updater transfer window")
    stock_addresses = stock_image.keys()
    results = []
    with tempfile.TemporaryDirectory() as temp:
        for mode, reverse, gain in PROFILES:
            name = f"SS001_FIXED_{mode.upper()}_{'REVERSE' if reverse else 'NORMAL'}_{gain}X_OFFLINE.hex"
            if selected_profile is not None and name != selected_profile:
                continue
            published = directory / name
            actual = published.read_bytes()
            sidecar = json.loads(published.with_suffix(".json").read_text(encoding="utf-8"))
            if sidecar.get("sha256") != digest(actual):
                raise ValueError(f"HEX/JSON fingerprint mismatch in {name}")
            rebuilt = Path(temp) / name
            expected = build(mode, reverse, gain, None, None, rebuilt)
            published_image = load_hex(published)
            changed = {address for address in stock_addresses
                       if published_image.get(address) != stock_image[address]}
            if (actual != rebuilt.read_bytes() or sidecar != expected
                    or published_image.keys() != stock_addresses
                    or not published_image or max(published_image) >= UPDATER_IMAGE_BYTES
                    or changed - profile_patch_addresses(mode)
                    or not stock_usb_paths_preserved(stock_image, published_image)
                    or not stock_i2c_update_entry_preserved(stock_image, published_image)
                    or not stock_tt_isr_paths_preserved(stock_image, published_image)
                    or not stock_tt_timer_paths_preserved(stock_image, published_image, mode)
                    or any(address >= APP_END for address in changed)
                    or len(actual) != len(stock_bytes)
                    or expected["additional_recorded_bytes"] != 0
                    or expected["flash_ready"] is not False
                    or expected["hardware_validated"] is not False):
                raise ValueError(f"published profile differs from audited OEM patch in {name}")
            results.append({"profile": name, "sha256": expected["sha256"],
                            "additional_rom_bytes": 0, "flash_ready": False})
    return results


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-dir", type=Path, default=ROOT / "build")
    parser.add_argument("--profile", help="Exact filename of one audited fixed profile")
    args = parser.parse_args()
    try:
        result = verify(args.input_dir, args.profile)
    except (OSError, ValueError, KeyError, json.JSONDecodeError) as exc:
        parser.exit(1, f"preflight FAILED: {exc}\n")
    print(json.dumps({"offline_preflight_passed": True, "profiles": result,
                      "hardware_validated": False, "flash_ready": False}, indent=2))


if __name__ == "__main__":
    main()
