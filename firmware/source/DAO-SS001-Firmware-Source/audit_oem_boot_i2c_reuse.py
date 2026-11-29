"""Authenticate historical OEM I2C CPU emulation without granting hardware approval."""
import hashlib
import json
from pathlib import Path

from rom_gate import EXPECTED_SHA256, STOCK


ROOT = Path(__file__).resolve().parent.parent
EVIDENCE = ROOT / "work" / "qa-stock-boot-i2c" / "AUDIT.json"


def audit():
    report = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    if hashlib.sha256(STOCK.read_bytes()).hexdigest() != EXPECTED_SHA256:
        raise ValueError("stock HEX changed")
    if report["stock_hex_sha256"] != EXPECTED_SHA256:
        raise ValueError("historical emulation used a different stock HEX")
    for relative_path, expected_digest in report["sha256"].items():
        source = (ROOT / relative_path).resolve()
        if not source.is_relative_to(ROOT.resolve()):
            raise ValueError("evidence path escaped project")
        if hashlib.sha256(source.read_bytes()).hexdigest() != expected_digest:
            raise ValueError(f"historical emulation evidence changed: {relative_path}")
    if (report["cpu_cases"] != len(report["cases"]) or
            report["candidate_continuation_cases"] != len(report["continuations"]) or
            report["hardwareBringupApproved"] or
            report["physical_memory_switch_resolved"]):
        raise ValueError("unexpected OEM boot emulation state")
    if not all(case["bus_faults"] == 0 for case in report["cases"]):
        raise ValueError("I2C emulator bus fault")
    return {
        "historical_cpu_cases": report["cpu_cases"],
        "historical_candidate_continuations": report["candidate_continuation_cases"],
        "authenticated_files": len(report["sha256"]),
        "oem_i2c_offline_model_verified": True,
        "physical_eeprom_mapping_qualified": False,
        "hardware_bringup_approved": False,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
