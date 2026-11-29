"""Apply only explicit same-size OEM code replacements with original-byte checks.

No unused-ROM insertion, relocation, loader writes, or hardware flashing.
"""

import argparse
import json
import os
from pathlib import Path
import tempfile

from rom_gate import APP_END, STOCK, audit, parse_hex


def record(address: int, data: bytes) -> str:
    """Serialize a standalone data record for the offline overlay builder."""
    body = bytes((len(data), address >> 8, address & 255, 0)) + data
    return ":" + (body + bytes((-sum(body) & 255,))).hex().upper()


def preserve_oem_records(image: dict[int, int]) -> bytes:
    """Rewrite stock data and checksums without changing updater record layout."""
    result = []
    for line in STOCK.read_bytes().splitlines(keepends=True):
        content = line.rstrip(b"\r\n")
        raw = bytes.fromhex(content[1:].decode("ascii"))
        count, address, kind = raw[0], int.from_bytes(raw[1:3], "big"), raw[3]
        if kind not in (0, 1):
            raise ValueError("unsupported stock updater record type")
        if kind == 0:
            updated = bytes(image[offset] for offset in range(address, address + count))
            if updated != raw[4:-1]:
                body = raw[:4] + updated
                line = b":" + (body + bytes((-sum(body) & 255,))).hex().upper().encode("ascii") + line[len(content):]
        result.append(line)
    return b"".join(result)


def apply_inplace(manifest: dict, destination: Path) -> dict:
    if destination.resolve() == STOCK.resolve():
        raise ValueError("cannot replace immutable OEM stock HEX")
    if manifest.get("format") != "ss001-oem-inplace-v1":
        raise ValueError("unsupported patch manifest")
    if not isinstance(manifest.get("patches"), list) or not manifest["patches"]:
        raise ValueError("empty patch set")
    original = parse_hex(STOCK)
    stock_audit = audit(STOCK)
    if manifest.get("stock_sha256") != stock_audit["stock_sha256"]:
        raise ValueError("manifest OEM hash mismatch")
    changed = dict(original)
    touched = set()
    for entry in manifest["patches"]:
        if not isinstance(entry, dict) or not all(k in entry for k in ("address", "expected", "replacement")):
            raise ValueError("patch entry must specify address, expected and replacement")
        address = entry["address"]
        if type(address) is not int or address < 0 or address >= APP_END:
            raise ValueError("patch starts outside application")
        if not isinstance(entry["expected"], str) or not isinstance(entry["replacement"], str):
            raise ValueError("patch byte strings must be hexadecimal text")
        before = bytes.fromhex(entry["expected"])
        after = bytes.fromhex(entry["replacement"])
        if not before or len(before) != len(after) or address + len(before) > APP_END:
            raise ValueError("patch must fit and preserve byte count")
        for offset, (expected_byte, replacement_byte) in enumerate(zip(before, after)):
            location = address + offset
            if location in touched or original.get(location) != expected_byte:
                raise ValueError(f"overlapping or mismatched OEM bytes at 0x{location:04X}")
            touched.add(location)
            changed[location] = replacement_byte
    rendered = preserve_oem_records(changed)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        candidate = Path(staging) / "candidate.hex"
        candidate.write_bytes(rendered)
        result = audit(candidate)
        if (not result["pass"] or parse_hex(candidate) != changed
                or set(changed) != set(original)
                or len(rendered) != len(STOCK.read_bytes())):
            raise ValueError("output failed OEM ROM safety gate")
        os.replace(candidate, destination)
    result["candidate"] = str(destination)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    print(json.dumps(apply_inplace(manifest, args.output), indent=2))


if __name__ == "__main__":
    main()
