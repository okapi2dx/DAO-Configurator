"""Recompile isolated 8051 TT components and report their ROM/RAM footprint.

This is a component estimate, not an OEM HEX linker or placement approval.
"""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from rom_gate import STOCK, audit


ROOT = Path(__file__).resolve().parent
BUILD = ROOT / "build"
COMPONENTS = (
    "tt_codec", "tt_journal", "tt_persist", "tt_hid_payload", "tt_feature_service"
)
SEGMENTS = ("CSEG", "DSEG", "OSEG", "XSEG", "BSEG")
AREA_PATTERN = re.compile(r"^A ([A-Z][A-Z0-9_]*) size ([0-9A-Fa-f]+) flags ", re.M)


def parse_rel_areas(text: str) -> dict[str, int]:
    areas = {}
    for match in AREA_PATTERN.finditer(text):
        name, size_hex = match.groups()
        if name in areas:
            raise ValueError(f"duplicate area: {name}")
        areas[name] = int(size_hex, 16)
    if "CSEG" not in areas:
        raise ValueError("missing CSEG area in SDCC .rel")
    return {name: areas.get(name, 0) for name in SEGMENTS}


def locate_sdcc() -> str:
    installed = shutil.which("sdcc")
    if installed:
        return installed
    configured = os.environ.get("SDCC_HOME")
    candidates = []
    if configured:
        candidates.extend((Path(configured) / "sdcc.exe", Path(configured) / "bin" / "sdcc.exe"))
    candidates.append(ROOT.parent / "work" / "sdcc-c251" / "sdcc-mcs251" / "bin" / "sdcc.exe")
    codex_root = Path.home() / "Documents" / "Codex"
    if codex_root.is_dir():
        candidates.extend(codex_root.glob("*/*/work/sdcc-c251/sdcc-mcs251/bin/sdcc.exe"))
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate.resolve())
    raise FileNotFoundError(
        "SDCC was not found in PATH, SDCC_HOME, or the existing Codex work toolchain"
    )


def measure() -> dict:
    BUILD.mkdir(exist_ok=True)
    sdcc = locate_sdcc()
    components = {}
    for name in COMPONENTS:
        source = ROOT / "firmware" / f"{name}.c"
        output = BUILD / f"{name}.rel"
        subprocess.run(
            [sdcc, "-mmcs51", "--model-small", "--opt-code-size", "-c", "-o", str(output), str(source)],
            cwd=BUILD, check=True, capture_output=True, text=True,
        )
        components[name] = parse_rel_areas(output.read_text(encoding="ascii"))
    baseline = audit(STOCK)
    cseg_total = sum(areas["CSEG"] for areas in components.values())
    contiguous_span = baseline["stock_largest_unrecorded_span_bytes"]
    # These are independent object sizes.  Report the RAM cost too, so
    # optimizing ROM alone cannot hide the OEM interrupt/RAM conflicts.
    segment_totals = {
        segment: sum(areas[segment] for areas in components.values())
        for segment in SEGMENTS
    }
    return {
        "compiler": subprocess.run([sdcc, "--version"], capture_output=True, text=True, check=True).stdout.strip(),
        "stock_sha256": baseline["stock_sha256"],
        "components": components,
        "component_segment_totals_bytes": segment_totals,
        "component_cseg_sum_bytes": cseg_total,
        "stock_unrecorded_app_bytes": baseline["app_unrecorded_bytes"],
        "unrecorded_minus_component_cseg_bytes": baseline["app_unrecorded_bytes"] - cseg_total,
        "largest_contiguous_unrecorded_span_start": baseline["stock_largest_unrecorded_span_start"],
        "largest_contiguous_unrecorded_span_bytes": contiguous_span,
        "estimated_code_overhead_budget_bytes": max(0, contiguous_span - cseg_total),
        "isolated_components_exceed_unrecorded_span": cseg_total > contiguous_span,
        "physical_rom_placement_qualified": False,
        "full_link_including_usb_i2c_runtime_completed": False,
        "note": "Component sizes exclude stock OEM calls, I2C/USB hooks, link libraries, startup and actual placement. Unrecorded bytes are not approved free ROM.",
    }


if __name__ == "__main__":
    report = measure()
    destination = BUILD / "rom-component-budget.json"
    destination.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
