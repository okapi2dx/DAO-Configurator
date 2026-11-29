"""Reproduce OEM USB EP0 emulator checks on untouched stock SS001 HEX.

The host emulator feeds synthetic setup packets and FIFO data. It cannot
certify real endpoint readiness, received lengths, USB timing, or IRQ ABI.
"""
import hashlib
import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from rom_gate import EXPECTED_SHA256, STOCK, parse_hex

ROOT = Path(__file__).resolve().parent
WORK = ROOT.parent / "work"
REPORT = ROOT / "build" / "stock-ep0-emulator-audit.json"
SOURCES = {
    "stock_control": WORK / "simulate_stock_control.c",
    "stock_length": WORK / "verify_stock_ep0_lengths.c",
    "core": WORK / "emu8051" / "core.c",
    "opcodes": WORK / "emu8051" / "opcodes.c",
    "disasm": WORK / "emu8051" / "disasm.c",
}
EXPECTED = {
    "stock_control": (
        "PASS: 12,288 synthetic SET_REPORT setup paths",
        "PASS: 6,144 synthetic vector 0043 D4=4/5 ID EF paths",
        "PASS: 28 short synthetic FIFO cases",
    ),
    "stock_length": (
        "PASS: stock SETUP prefix clears F9 at DB10/DD0",
        "No RX length/ready/flush proof.",
    ),
}


def audit() -> dict:
    stock_hash = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    if stock_hash != EXPECTED_SHA256:
        raise ValueError("Stock HEX changed; emulator audit aborted")
    compiler = shutil.which("gcc")
    if compiler is None:
        raise FileNotFoundError("gcc required for source-based emulator audit")
    original = parse_hex(STOCK)
    if any(address < 0 or address >= 65536 for address in original):
        raise ValueError("OEM HEX address outside 64-KiB emulator ROM")
    memory = bytearray([0xFF]) * 65536
    for address, byte in original.items():
        memory[address] = byte

    results = {}
    with tempfile.TemporaryDirectory(prefix="ss001-stock-ep0-") as directory:
        temporary = Path(directory)
        binary = temporary / "stock.bin"
        binary.write_bytes(memory)
        for name, source in (
            ("stock_control", SOURCES["stock_control"]),
            ("stock_length", SOURCES["stock_length"]),
        ):
            exe = temporary / f"{name}.exe"
            subprocess.run(
                [compiler, "-O2", "-I" + str(WORK / "emu8051"),
                 str(source), str(SOURCES["core"]), str(SOURCES["opcodes"]),
                 str(SOURCES["disasm"]), "-o", str(exe)],
                check=True, capture_output=True, text=True, cwd=WORK.parent,
            )
            completed = subprocess.run(
                [str(exe), str(binary)], capture_output=True,
                text=True, cwd=WORK.parent, timeout=60,
            )
            if completed.returncode != 0:
                raise RuntimeError(
                    f"{name}: emulator exited {completed.returncode}: "
                    f"{completed.stdout}\n{completed.stderr}"
                )
            if not all(line in completed.stdout for line in EXPECTED[name]):
                raise RuntimeError(f"{name}: expected emulator checks missing")
            results[name] = {
                "result": "PASS",
                "observed_output": completed.stdout.strip().splitlines(),
            }

    return {
        "source_hex_sha256": stock_hash,
        "source_file_sha256": {
            name: hashlib.sha256(path.read_bytes()).hexdigest()
            for name, path in SOURCES.items()
        },
        "compiled_from_current_sources": True,
        "tests": results,
        "synthetic_stock_set_feature_accepted_ids": ["0xEF", "0xF4", "0xF5", "0xF8"],
        "synthetic_stock_set_feature_id_zero_accepted": False,
        "synthetic_stock_set_feature_id_one_accepted": False,
        "stock_set_report_out_reads": {
            "stock_mode_0": 10,
            "stock_mode_1": 18,
        },
        "real_usb_rx_length_ready_fifo_proven": False,
        "stock_gamepad_feature_id_zero_supported": False,
        "oem_rom_modified": False,
        "hardware_bringup_approved": False,
        "note": (
            "Emulator expectations describe only the tested OEM setup paths. "
            "Changing a HID report descriptor alone cannot enable the proposed "
            "8-byte Feature ID 0. Actual USB IRQ routing, safe patch placement, "
            "runtime TT application, and EEPROM hardware remain unverified."
        ),
    }


if __name__ == "__main__":
    result = audit()
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "source_hex_sha256": result["source_hex_sha256"],
        "stock_control": result["tests"]["stock_control"]["result"],
        "stock_length": result["tests"]["stock_length"]["result"],
        "synthetic_stock_set_feature_id_zero_accepted":
            result["synthetic_stock_set_feature_id_zero_accepted"],
        "real_usb_rx_length_ready_fifo_proven":
            result["real_usb_rx_length_ready_fifo_proven"],
    }, indent=2))

