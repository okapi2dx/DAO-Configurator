"""Reproducible read-only matrix of OEM HID EP0 SETUP routes.

This emulator feeds synthetic SETUP bytes. It does not verify real endpoint
timing, report descriptors, received USB data, or actual HID support.
"""
import csv
import hashlib
import io
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from rom_gate import EXPECTED_SHA256, STOCK, parse_hex

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent / "work"
SOURCE = ROOT / "probe_oem_ep0_routes.c"
EMULATOR = [WORK / "emu8051" / name
            for name in ("core.c", "opcodes.c", "disasm.c")]
OUTPUT = ROOT / "build" / "stock-ep0-routes-audit.json"
REPORT_IDS = (0, 1, 0xEF, 0xF4, 0xF5, 0xF8)
ACCEPTED_SET_IDS = (0xEF, 0xF4, 0xF5, 0xF8)
CONFIGURATOR_FEATURE_REPORT_ID = 1


def audit() -> dict:
    digest = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError("OEM HEX SHA256 mismatch; route probe aborted")
    compiler = shutil.which("gcc")
    if compiler is None:
        raise FileNotFoundError("MinGW GCC required for source emulator")
    memory = bytearray([0xFF]) * 65536
    for address, value in parse_hex(STOCK).items():
        if not 0 <= address < len(memory):
            raise ValueError("OEM address outside emulator ROM")
        memory[address] = value

    with tempfile.TemporaryDirectory(prefix="ss001-ep0-routes-") as name:
        temp = Path(name)
        rom_path = temp / "stock.bin"
        exe_path = temp / "routes.exe"
        rom_path.write_bytes(memory)
        subprocess.run(
            [compiler, "-O2", "-I" + str(WORK / "emu8051"),
             str(SOURCE), *(str(path) for path in EMULATOR),
             "-o", str(exe_path)],
            cwd=ROOT, check=True, capture_output=True, text=True,
            timeout=45,
        )
        result = subprocess.run(
            [str(exe_path), str(rom_path)], cwd=ROOT,
            check=True, capture_output=True, text=True, timeout=45,
        )
    rows = list(csv.DictReader(io.StringIO(result.stdout)))
    expected_keys = {
        (mode, direction, report_type, interface, report_id, length)
        for mode in (0, 1)
        for direction in (0, 1)
        for report_type in (1, 2, 3)
        for interface in (0, 1, 2)
        for report_id in REPORT_IDS
        for length in (0, 1, 7, 8, 9, 64)
    }
    seen = set()
    anomalies = []
    other_get_routes = []
    other_set_routes = []
    for row in rows:
        vals = {key: int(value) for key, value in row.items()}
        key = (vals["mode"], vals["get"], vals["report_type"], vals["interface"],
               vals["id"], vals["length"])
        if key not in expected_keys or key in seen:
            raise AssertionError(f"unexpected/duplicate EP0 case {key}")
        seen.add(key)
        if vals["completed"] != 1 or vals["setup_reads"] != 8 or vals["faults"]:
            raise AssertionError(f"incomplete synthetic setup {key}: {vals}")
        is_get = bool(vals["get"])
        accepted = (
            (vals["report_type"] == 2 and (vals["mode"] == 0 or vals["id"] == 1))
            or (vals["report_type"] == 3 and vals["id"] in ACCEPTED_SET_IDS)
        )
        pending = 0 if is_get else int(accepted)
        low_bits = 1 if (is_get or accepted) else 2
        if not is_get and vals["report_type"] != 3:
            other_set_routes.append({
                "type": vals["report_type"], "mode": vals["mode"],
                "interface": vals["interface"], "id": vals["id"],
                "length": vals["length"], "pending": vals["set_pending"],
                "e1_low": vals["e1_low"], "f1_low": vals["f1_low"],
            })
        if (vals["set_pending"] != pending or
            vals["e1_low"] != low_bits or vals["f1_low"] != low_bits):
            raise AssertionError(f"unexpected SETUP state {key}: {vals}")
        expected_sent = 0 if not is_get else vals["length"]
        # The mode-1 F5 path sends an additional 10 synthetic FIFO bytes.
        # This path is unsafe to assume as a report readback implementation.
        if is_get and vals["report_type"] == 3 and vals["mode"] == 1 and vals["id"] == 0xF5:
            expected_sent += 10
            anomalies.append({
                "mode": vals["mode"], "interface": vals["interface"],
                "report_id": "0xF5", "requested_bytes": vals["length"],
                "synthetic_fifo_written_bytes": vals["sent"],
            })
        if is_get and vals["report_type"] != 3:
            # Stock Input GET writes a fixed 49 synthetic bytes, including
            # zero-length requests. Output GET follows the requested length.
            expected_other_get = 49 if vals["report_type"] == 1 else vals["length"]
            if vals["sent"] != expected_other_get:
                raise AssertionError(f"unexpected non-Feature GET size {key}: {vals}")
            other_get_routes.append({
                "type": vals["report_type"], "mode": vals["mode"],
                "interface": vals["interface"], "id": vals["id"],
                "length": vals["length"], "sent": vals["sent"],
            })
            continue
        if vals["sent"] != expected_sent:
            raise AssertionError(f"unexpected synthetic send length {key}: {vals}")
    if seen != expected_keys or len(rows) != 1296 or len(anomalies) != 18:
        raise AssertionError("incomplete route coverage")

    # A stock Output SET path exists, but this alone does not show that its
    # receiving FIFO can carry the eight-byte TT profile safely.
    output_set_id_one_mode_one = [
        route for route in other_set_routes
        if route["type"] == 2 and route["mode"] == 1 and route["id"] == 1
    ]
    if len(output_set_id_one_mode_one) != 18 or any(
        route["pending"] != 1 for route in output_set_id_one_mode_one
    ):
        raise AssertionError("OEM mode-1 Output SET Report ID 1 route changed")
    output_set_lengths = sorted({route["length"] for route in output_set_id_one_mode_one})
    if output_set_lengths != [0, 1, 7, 8, 9, 64]:
        raise AssertionError("OEM Output SET length coverage changed")

    return {
        "oem_hex_sha256": digest,
        "probe_source_sha256": hashlib.sha256(SOURCE.read_bytes()).hexdigest(),
        "emulator_sources_sha256": {
            path.name: hashlib.sha256(path.read_bytes()).hexdigest()
            for path in EMULATOR
        },
        "synthetic_cases_checked": len(rows),
        "modes_checked": [0, 1],
        "interfaces_checked": [0, 1, 2],
        "requested_lengths": [0, 1, 7, 8, 9, 64],
        "report_types_checked": [1, 2, 3],
        "other_get_routes": other_get_routes,
        "oem_input_get_fixed_synthetic_bytes": 49,
        "oem_output_get_follows_requested_length": True,
        "other_set_routes": other_set_routes,
        "oem_output_set_report_accepts_id_0_in_mode_0": True,
        "oem_output_set_report_accepts_id_1_in_mode_1": True,
        "oem_mode_1_output_set_id_1_cases": len(output_set_id_one_mode_one),
        "oem_mode_1_output_set_id_1_pending_lengths": output_set_lengths,
        "oem_mode_1_output_set_id_1_setup_length_filtered": False,
        "oem_mode_1_output_set_id_1_rx_fifo_qualified": False,
        "oem_input_set_report_rejected": True,
        "report_ids_checked": [f"0x{report_id:02X}" for report_id in REPORT_IDS],
        "set_report_accepted_ids_all_modes_interfaces": [
            f"0x{report_id:02X}" for report_id in ACCEPTED_SET_IDS
        ],
        "set_report_id_0_or_1_accepted": False,
        "configurator_feature_report_id": CONFIGURATOR_FEATURE_REPORT_ID,
        "configurator_report_id_accepted_by_stock_feature_set": (
            CONFIGURATOR_FEATURE_REPORT_ID in ACCEPTED_SET_IDS
        ),
        "get_report_sent_for_all_probed_ids": True,
        "get_report_is_settings_readback": False,
        "get_mode_1_f5_excess_fifo_cases": anomalies,
        "get_mode_1_f5_exceeds_requested_length": True,
        "oem_hid_feature_exchange_qualified": False,
        "rx_length_ready_and_irq_abi_verified": False,
        "real_device_tested": False,
        "oem_hex_modified": False,
        "note": (
            "Synthetic CPU and FIFO events only. Interface-independence and "
            "GET response do not establish valid USB HID Feature support. "
            "Mode-1 F5 extra bytes are a simulated condition, not an observed "
            "USB transfer. A safe EP0 hook and full ROM/RAM audit are pending."
        ),
    }


if __name__ == "__main__":
    report = audit()
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": "PASS", "cases": report["synthetic_cases_checked"],
        "set_id_0_1_supported": report["set_report_id_0_or_1_accepted"],
        "mode_1_f5_overlength_cases": len(report["get_mode_1_f5_excess_fifo_cases"]),
        "device_qualified": report["oem_hid_feature_exchange_qualified"],
    }, indent=2))
