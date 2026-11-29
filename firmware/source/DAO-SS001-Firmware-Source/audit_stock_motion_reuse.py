"""Measure stock-motion reuse and examine the existing fixed reverse hook."""

import argparse
import hashlib
import json
import sys
from pathlib import Path

from audit_paged_memory import ROOT, measure_stock_motion_reuse_bound
from rom_gate import STOCK, parse_hex

sys.path.insert(0, str(ROOT.parent / "work"))
from verify_oem_hook_axis_paths import execute

REVERSE_HASH = "4913fe36edd689b41be6346ab1f0f3085964080d3d121cb2f49db1c0ecec3815"


def inspect_reverse(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != REVERSE_HASH:
        raise ValueError("unexpected reverse profile")
    stock, modified = parse_hex(STOCK), parse_hex(path)
    trials = 0
    for start, end, counter, sign in ((0x1A13, 0x1A31, 0x6D, -1),
                                      (0x1AB3, 0x1AD1, 0x6A, 1)):
        for axis in range(256):
            for reload_value in (0, 1, 2, 255):
                output = execute(modified, start, end, axis, 0, reload_value, counter)
                original = execute(stock, start, end, axis, 0, reload_value, counter)
                if output[0] != (axis + sign) & 0xff or output[1] != original[1]:
                    raise AssertionError("reverse path mismatch")
                trials += 1
    # The existing hook substitutes mode 2 even when the OEM mode is 1.
    original = execute(stock, 0x1A13, 0x1A31, 0x40, 1, 2, 0x6D)
    replaced = execute(modified, 0x1A13, 0x1A31, 0x40, 1, 2, 0x6D)
    if original[0] != 0x7F or replaced[0] != 0x3F:
        raise AssertionError("mode-1 interaction changed")
    return {
        "normal_mode_axis_cases": trials,
        "fixed_reverse_added_bytes": len(modified.keys() - stock.keys()),
        "fixed_reverse_changed_existing_bytes": sum(
            modified[addr] != stock[addr] for addr in modified.keys() & stock.keys()),
        "mode_1_output_changed_by_fixed_hook": True,
        "dynamic_settings_integrated": False,
        "physical_device_verified": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path,
                        help="path to the previously audited analog reverse profile")
    profile = parser.parse_args().profile
    report = {"size_bound": measure_stock_motion_reuse_bound(),
              "fixed_reverse_hook": inspect_reverse(profile)}
    path = ROOT / "build" / "stock-motion-reuse-audit.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
