"""Synthetic OEM Output SET data-stage coverage on immutable stock ROM.

This test provides twenty synthetic FIFO bytes for mode 1, showing
additional reads after its first eighteen. Real USB timing remains unknown.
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
WORK = ROOT.parent / "work" / "emu8051"
SOURCE = ROOT / "probe_oem_output_receive.c"


def audit():
    digest = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA256:
        raise ValueError("OEM HEX changed")
    compiler = shutil.which("gcc")
    if not compiler:
        raise FileNotFoundError("gcc required")
    rom = bytearray([0xff] * 65536)
    for address, value in parse_hex(STOCK).items():
        rom[address] = value
    with tempfile.TemporaryDirectory(prefix="ss001-output-data-") as directory:
        folder = Path(directory)
        stock_binary = folder / "stock.bin"
        binary = folder / "probe.exe"
        stock_binary.write_bytes(rom)
        subprocess.run(
            [compiler, "-O2", "-I" + str(WORK), str(SOURCE),
             *(str(WORK / f) for f in ("core.c", "opcodes.c", "disasm.c")),
             "-o", str(binary)],
            check=True, capture_output=True, text=True, timeout=45,
        )
        run = subprocess.run(
            [str(binary), str(stock_binary)], check=True,
            capture_output=True, text=True, timeout=45,
        )
    rows = [{k: (v if k.endswith("_sites") else int(v)) for k, v in row.items()}
            for row in csv.DictReader(io.StringIO(run.stdout))]
    expected = {
        (mode, length, available) for mode in (0, 1)
        for length in (0, 1, 7, 8, 9, 10, 18, 64)
        for available in (8, 20 if mode else 10)
    }
    if len(rows) != 32 or {(r["mode"], r["setup_length"], r["available"]) for r in rows} != expected:
        raise AssertionError("incomplete output data-stage matrix")
    for row in rows:
        mode = row["mode"]
        short = row["available"] == 8
        if (row["fifo_reads"] != (8 if short else 20 if mode else 10)
                or row["pending_after"] != 0
                or row["faults"] != (1 if short else 0)
                or row["underflows"] != (1 if short else 0)):
            raise AssertionError(f"unexpected synthetic receive path: {row}")
    memory_changes = {}
    short_packet_changes = {}
    for mode in (0, 1):
        counts = {
            (row["lower_changes"], row["upper_changes"], row["xram_changes"])
            for row in rows if row["mode"] == mode and row["available"] > 8
        }
        if len(counts) != 1:
            raise AssertionError(f"setup length changes memory footprint in mode {mode}: {counts}")
        sites = {
            (row["lower_sites"], row["upper_sites"])
            for row in rows if row["mode"] == mode and row["available"] > 8
        }
        if len(sites) != 1:
            raise AssertionError(f"setup length changes observed RAM addresses in mode {mode}")
        lower_sites, upper_sites = sites.pop()
        lower, upper, xram = counts.pop()
        if len(lower_sites.split(";")) != lower or len(upper_sites.split(";")) != upper:
            raise AssertionError("RAM address count mismatch")
        memory_changes[str(mode)] = {
            "lower_iram_changed_bytes": lower,
            "upper_iram_changed_bytes": upper,
            "xram_changed_bytes": xram,
            "lower_iram_changed_addresses": lower_sites.split(";"),
            "upper_iram_changed_addresses": upper_sites.split(";"),
        }
        short_rows = [row for row in rows if row["mode"] == mode and row["available"] == 8]
        short_signatures = {
            (row["fifo_reads"], row["faults"], row["underflows"],
             row["lower_sites"], row["upper_sites"], row["xram_changes"])
            for row in short_rows
        }
        if len(short_rows) != 8 or len(short_signatures) != 1:
            raise AssertionError("short receive unexpectedly depends on SETUP wLength")
        if any(row["xram_changes"] for row in short_rows):
            raise AssertionError("short receive touched external RAM")
        short_packet_changes[str(mode)] = {
            "fifo_reads": 8,
            "first_underflow_after_fifo_bytes": 8,
            "setup_length_invariant": True,
            "xram_changed_bytes": 0,
        }
    report = {
        "source_hex_sha256": digest,
        "synthetic_cases": len(rows),
        "eight_byte_fifo_short_cases": 16,
        "eight_byte_fifo_underflow_detected": True,
        "eight_byte_fifo_short_behavior_by_mode": short_packet_changes,
        "mode_0_reads_with_ten_byte_fifo": 10,
        "mode_1_reads_with_twenty_byte_fifo": 20,
        "mode_1_requires_more_than_eighteen_fifo_bytes": True,
        "setup_length_filtered": False,
        "synthetic_post_receive_memory_changes_by_mode": memory_changes,
        "memory_change_counts_invariant_across_setup_lengths": True,
        "memory_ownership_proven": False,
        "actual_receive_length_ready_irq_proven": False,
        "oem_rom_modified": False,
        "device_qualified": False,
    }
    output = ROOT / "build" / "stock-output-receive-audit.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
