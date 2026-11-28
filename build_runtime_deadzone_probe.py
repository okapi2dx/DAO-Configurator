"""Build the CPU-only SS001 dynamic deadzone transport probe."""

import argparse
import importlib.util
from pathlib import Path
import sys

import build_oem_angular_experimental as angular
import build_oem_tt_profile as base


THRESHOLD = 0x5D


def build_probe(legacy_work: Path) -> bytes:
    source = legacy_work / "build_fixed64_eeprom_probe_9645.py"
    spec = importlib.util.spec_from_file_location("legacy_deadzone_transport", source)
    if spec is None or spec.loader is None:
        raise ValueError("fixed64 transport builder unavailable")
    module = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(legacy_work))
    try:
        spec.loader.exec_module(module)
        legacy_stock, transport, _ = module.build()
    finally:
        sys.path.pop(0)
    stock_file = base.ROOT / "SS001_v1.23_stock.hex"
    if base.digest(stock_file.read_bytes()) != base.STOCK_HASH:
        raise ValueError("stock HEX fingerprint mismatch")
    stock = base.load_hex(stock_file)
    if any(legacy_stock[address] != value for address, value in stock.items()):
        raise ValueError("transport built from a different stock HEX")
    image = bytearray(transport)

    def replace_block(start_signature: str, end_signature: str, body: bytes) -> None:
        start = bytes.fromhex(start_signature)
        end = bytes.fromhex(end_signature)
        if image.count(start, 0x3800, 0x3EF0) != 1 or image.count(end, 0x3800, 0x3EF0) != 1:
            raise ValueError("unexpected transport code layout")
        first = image.index(start, 0x3800, 0x3EF0)
        last = image.index(end, first, 0x3EF0)
        if len(body) > last - first:
            raise ValueError("replacement exceeds transport block")
        image[first:last] = body.ljust(last - first, b"\xff")

    # GET returns DZP1, the current pulse threshold, and zero padding.
    # Keep the existing report size and EP0 completion path.
    reply = bytearray.fromhex("c0 a8 c2 af 75 db 10 75 dd 00 90 ff dc")
    for value in b"DZP1":
        reply.extend((0x74, value, 0xF0))
    reply.extend((0xE5, THRESHOLD, 0xF0))
    reply.extend(bytes.fromhex("7e 3b e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6"))
    replace_block("c0 a8 c2 af c0 94 78 00 90 80 10",
                  "e5 4b 64 09 60 03 02 38 c7 d2 31 02 36 c6", reply)

    # Reuse the original fixed64 header, range, reserved-byte and CRC checks.
    # On success apply just the deadzone at frame offset 13, in RAM only.
    update = angular.runtime_deadzone_update_code(THRESHOLD)
    commit = bytearray.fromhex("90 82 1b e0 12 00 00 75 db 10 75 dd 00 75 f9 00 d0 94 d0 a8 02 36 c6")
    start = image.index(bytes.fromhex("90 80 10 74 a5 f0 a3 74 02 f0"), 0x3800, 0x3EF0)
    commit[5:7] = (start + len(commit)).to_bytes(2, "big")
    replace_block("90 80 10 74 a5 f0 a3 74 02 f0", "e8 24 10 f5 82 75 83 80 e0 fe", commit + update)

    fixed = base.ROOT / "build/verification-fixed-analog-axis/SS001_VERIFY_FIXED_ANALOG_2X_DZ12_OFFLINE.hex"
    candidate = base.load_hex(fixed)
    for address, value in candidate.items():
        if value != stock[address]:
            if image[address] != stock[address]:
                raise ValueError(f"turntable and USB patches overlap at 0x{address:04X}")
            image[address] = value
    for positive, (start, end) in zip((True, False), angular.GATE_RANGES):
        image[start:end] = angular.gate_code(start, end, None, positive,
                                             runtime_deadzone_address=THRESHOLD)
    image[0x433:0x435] = b"\x51\x96"
    return bytes(image).ljust(65536, b"\xff")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_work", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    if not args.destination.name.endswith("_PC_ONLY.bin"):
        parser.error("use a *_PC_ONLY.bin destination")
    args.destination.write_bytes(build_probe(args.legacy_work.resolve()))
