"""Audit a stock Intel HEX and a proposed OEM-preserving extension.

The script is read-only. It never writes a flashable image or accesses USB.
"""

import argparse
import hashlib
import json
from pathlib import Path


def load_hex(path: Path) -> dict[int, int]:
    memory: dict[int, int] = {}
    address_base = 0
    ended = False
    for line_number, line in enumerate(path.read_text(encoding="ascii").splitlines(), 1):
        if not line.startswith(":"):
            raise ValueError(f"{path}:{line_number}: missing HEX prefix")
        record = bytes.fromhex(line[1:])
        if len(record) < 5 or len(record) != record[0] + 5 or sum(record) % 256:
            raise ValueError(f"{path}:{line_number}: invalid length/checksum")
        count = record[0]
        offset = int.from_bytes(record[1:3], "big")
        record_type = record[3]
        data = record[4:-1]
        if ended:
            raise ValueError(f"{path}:{line_number}: data after EOF")
        if record_type == 0:
            for index, byte in enumerate(data):
                address = address_base + offset + index
                if address in memory and memory[address] != byte:
                    raise ValueError(f"{path}:{line_number}: conflicting record at 0x{address:04X}")
                memory[address] = byte
        elif record_type == 1:
            if count or offset:
                raise ValueError(f"{path}:{line_number}: invalid EOF record")
            ended = True
        elif record_type == 2:
            if count != 2:
                raise ValueError("invalid segment address record")
            address_base = int.from_bytes(data, "big") << 4
        elif record_type == 4:
            if count != 2:
                raise ValueError("invalid linear address record")
            address_base = int.from_bytes(data, "big") << 16
        elif record_type not in (3, 5):
            raise ValueError(f"unsupported HEX record type {record_type}")
    if not ended:
        raise ValueError(f"{path}: missing EOF")
    return memory


def ranges(addresses: list[int]) -> list[dict[str, int | str]]:
    if not addresses:
        return []
    groups = []
    first = last = addresses[0]
    for address in addresses[1:]:
        if address != last + 1:
            groups.append({"start": f"0x{first:04X}", "end": f"0x{last:04X}", "bytes": last - first + 1})
            first = address
        last = address
    groups.append({"start": f"0x{first:04X}", "end": f"0x{last:04X}", "bytes": last - first + 1})
    return groups


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stock", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("--expected-stock-sha256", default=None)
    parser.add_argument("--max-app-address", type=lambda s: int(s, 0), default=0x4000)
    parser.add_argument("--allow-changed", action="append", default=[], help="inclusive original range START:END")
    parser.add_argument("--allow-added", action="append", default=[], help="inclusive extension range START:END")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()

    digest = hashlib.sha256(args.stock.read_bytes()).hexdigest()
    if args.expected_stock_sha256 and digest != args.expected_stock_sha256.lower():
        parser.error("stock HEX fingerprint mismatch")
    stock = load_hex(args.stock)
    candidate = load_hex(args.candidate)
    changed = sorted(address for address in stock.keys() & candidate.keys() if stock[address] != candidate[address])
    added = sorted(candidate.keys() - stock.keys())
    removed = sorted(stock.keys() - candidate.keys())
    out_of_bounds = sorted(address for address in candidate if address >= args.max_app_address)

    def covered(address: int, windows: list[str]) -> bool:
        for window in windows:
            start, end = (int(value, 0) for value in window.split(":"))
            if start <= address <= end:
                return True
        return False

    unexpected_changed = [address for address in changed if not covered(address, args.allow_changed)]
    unexpected_added = [address for address in added if not covered(address, args.allow_added)]
    strict_layout = not (removed or out_of_bounds or unexpected_changed or unexpected_added)
    report = {
        "stock_sha256": digest,
        "candidate_sha256": hashlib.sha256(args.candidate.read_bytes()).hexdigest(),
        "stock_recorded_bytes": len(stock),
        "candidate_recorded_bytes": len(candidate),
        "changed_existing_bytes": len(changed),
        "new_bytes": len(added),
        "removed_stock_bytes": len(removed),
        "changed_ranges": ranges(changed),
        "added_ranges": ranges(added),
        "removed_ranges": ranges(removed),
        "outside_configured_app_window": ranges(out_of_bounds),
        "structurally_preserves_stock": not removed and not out_of_bounds,
        "unexpected_changed_ranges": ranges(unexpected_changed),
        "unexpected_added_ranges": ranges(unexpected_added),
        "strict_hook_layout_valid": strict_layout,
        "hardware_validated": False,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if not strict_layout:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
