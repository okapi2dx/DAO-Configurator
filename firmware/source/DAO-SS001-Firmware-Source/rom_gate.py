"""Strict, offline ROM gate for an incremental SS001 OEM-based rebuild."""

import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STOCK = ROOT / "stock" / "SS001_v1.23.hex"
EXPECTED_SHA256 = "fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c"
APP_END = 0x3F40


def parse_hex(path: Path) -> dict[int, int]:
    memory: dict[int, int] = {}
    base = 0
    eof = False
    for number, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
        if not line.startswith(":"):
            raise ValueError(f"line {number}: invalid Intel HEX header")
        try:
            record = bytes.fromhex(line[1:])
        except ValueError as exc:
            raise ValueError(f"line {number}: invalid hexadecimal data") from exc
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) % 256:
            raise ValueError(f"line {number}: invalid record length or checksum")
        if eof:
            raise ValueError(f"line {number}: records after EOF")
        count = record[0]
        address = (record[1] << 8) | record[2]
        kind = record[3]
        data = record[4:-1]
        if kind == 0:
            if address + count > 0x10000:
                raise ValueError(f"line {number}: record crosses a 64 KiB segment")
            for offset, value in enumerate(data):
                absolute = base + address + offset
                if absolute in memory:
                    raise ValueError(f"line {number}: overlapping record at 0x{absolute:X}")
                memory[absolute] = value
        elif kind == 1:
            if count or address:
                raise ValueError(f"line {number}: malformed EOF")
            eof = True
        elif kind == 2:
            if count != 2 or address:
                raise ValueError(f"line {number}: malformed extended segment")
            base = int.from_bytes(data, "big") << 4
        elif kind == 4:
            if count != 2 or address:
                raise ValueError(f"line {number}: malformed extended linear")
            base = int.from_bytes(data, "big") << 16
        else:
            raise ValueError(f"line {number}: unsupported Intel HEX record type {kind}")
    if not eof:
        raise ValueError("missing EOF record")
    return memory


def audit(candidate: Path) -> dict:
    stock_hash = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    if stock_hash != EXPECTED_SHA256:
        raise ValueError("OEM source hash mismatch")
    original = parse_hex(STOCK)
    proposed = parse_hex(candidate)
    changed = sorted(address for address in set(original) | set(proposed)
                     if original.get(address) != proposed.get(address))
    added = sorted(set(proposed) - set(original))
    removed = sorted(set(original) - set(proposed))
    forbidden = [address for address in changed if address >= APP_END]
    used_below = sum(address < APP_END for address in proposed)
    highest_below = max((address for address in proposed if address < APP_END), default=-1)
    highest_overall = max(proposed, default=-1)
    # The missing-byte total is not a contiguous placement budget. Report
    # candidate spans separately without treating them as safe to overwrite.
    occupied = sorted(address for address in original if address < APP_END)
    gaps = []
    start = 0
    for address in occupied:
        if address > start:
            gaps.append((start, address - start))
        start = address + 1
    if start < APP_END:
        gaps.append((start, APP_END - start))
    largest_gap_start, largest_gap_size = max(gaps, key=lambda gap: gap[1], default=(0, 0))
    # Counting explicit bytes alone cannot establish the end of the linked image.
    # The stock image itself has reserved/loader bytes above APP_END.
    address_overflow = any(address >= APP_END and address not in original for address in proposed)
    report = {
        "candidate": str(candidate),
        "stock_sha256": stock_hash,
        "candidate_sha256": hashlib.sha256(candidate.read_bytes()).hexdigest(),
        "rom_limit_exclusive": f"0x{APP_END:04X}",
        "stock_explicit_bytes": len(original),
        "candidate_explicit_bytes_below_limit": used_below,
        "candidate_explicit_bytes_above_limit": len(proposed) - used_below,
        "candidate_highest_app_address": f"0x{highest_below:04X}" if highest_below >= 0 else None,
        "candidate_highest_address": f"0x{highest_overall:04X}" if highest_overall >= 0 else None,
        "candidate_address_span_below_limit": highest_below + 1,
        "app_unrecorded_bytes": APP_END - used_below,
        "stock_largest_unrecorded_span_start": f"0x{largest_gap_start:04X}",
        "stock_largest_unrecorded_span_bytes": largest_gap_size,
        "stock_unrecorded_spans_qualified_for_placement": False,
        "changed_bytes": len(changed),
        "added_bytes": len(added),
        "removed_bytes": len(removed),
        "first_changed_addresses": [f"0x{x:04X}" for x in changed[:16]],
        "forbidden_reserved_changes": [f"0x{x:04X}" for x in forbidden[:16]],
        "rom_overflow": address_overflow,
        "rom_placement_qualified": False,
        "stock_identical": not changed,
        "pass": not forbidden and not address_overflow,
        "hardware_qualified": False,
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("candidate", nargs="?", type=Path, default=STOCK)
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    result = audit(args.candidate)
    if args.report:
        args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
    if not result["pass"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
