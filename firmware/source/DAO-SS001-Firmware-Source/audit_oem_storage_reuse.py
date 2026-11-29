"""Cross-check legacy live EEPROM evidence before OEM-HEX storage reuse."""
import hashlib
import json
from pathlib import Path
import sys

from rom_gate import STOCK, EXPECTED_SHA256

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT.parent / "outputs" / "ss001-firmware" / "experimental-fixed64-eeprom-9645"
sys.path.insert(0, str(ROOT.parent / "work"))
from audit_oem_eeprom_partition import KNOWN_OEM_REGIONS, partition_gate


def audit():
    if hashlib.sha256(STOCK.read_bytes()).hexdigest() != EXPECTED_SHA256:
        raise ValueError("stock HEX identity mismatch")
    summary = json.loads((EVIDENCE / "LIVE_RETENTION_VERIFICATION.json").read_text(encoding="utf-8-sig"))
    if summary["revision"] != "9645" or summary["slot"] != "3F80..3F8F":
        raise ValueError("unexpected historical diagnostic layout")
    for kind in ("stage", "retention"):
        content = (EVIDENCE / summary[f"{kind}_evidence"]).read_bytes()
        if hashlib.sha256(content).hexdigest() != summary[f"{kind}_sha256"]:
            raise ValueError(f"historical {kind} evidence integrity failure")
    retention = json.loads((EVIDENCE / summary["retention_evidence"]).read_text(encoding="utf-8-sig"))
    if not (summary["fixed64_staged_and_readback_verified"]
            and summary["read_only_after_reconnect_verified"]
            and retention["Status"] == "READ_ONLY_MATCH"
            and retention["HostSetRequests"] == 0
            and retention["ReadBack"] == retention["Expected"]):
        raise ValueError("historical diagnostic retention unverified")
    diagnostic = partition_gate(0x3F80, 16, 0x4000)
    # The firmware journal requires two adjacent eight-byte records.  Check
    # each half independently so a successful historical single-slot readback
    # cannot accidentally be promoted to an approved writable journal.
    journal_slots = [partition_gate(start, 8, 0x4000)
                     for start in (0x3F80, 0x3F88)]
    if not diagnostic["nominal_updater_window_overlap"] or diagnostic["independent_partition_qualified"]:
        raise ValueError("diagnostic slot was incorrectly accepted for stock persistence")
    if KNOWN_OEM_REGIONS["stock_settings_record"] != (0x3FE8, 0x3FEE):
        raise ValueError("OEM stock storage footprint unexpectedly changed")
    return {
        "historical_diagnostic_slot": summary["slot"],
        "historical_usb_reconnect_readback": True,
        "historical_settings_applied": bool(summary["settings_applied"]),
        "diagnostic_slot_overlaps_updater_window": diagnostic["nominal_updater_window_overlap"],
        "proposed_two_slot_journal": journal_slots,
        "proposed_two_slot_journal_qualified": all(
            slot["independent_partition_qualified"] for slot in journal_slots),
        "known_stock_settings_region": "0x3FE8..0x3FED",
        "oem_storage_partition_qualified": False,
        "hardware_bringup_approved": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
