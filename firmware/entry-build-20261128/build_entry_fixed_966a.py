"""Build the compact REV966A firmware with IIDX Entry Model fixed."""

import argparse
from pathlib import Path

from build_controller_mode_9669 import build_controller_mode
from build_phase_probe import write_phase_hex
from verify_oem_integration import load_hex


def build_entry_fixed(work: Path) -> bytes:
    image = bytearray(
        build_controller_mode(
            work,
            auto_reconnect=True,
            compact=True,
            extra_dense=True,
            reuse_short_descriptor=True,
        )
    )

    # The startup routine normally copies the saved mode into both runtime
    # mode bytes. Write 1 to both bytes so every boot selects IIDX Entry.
    mode_initialization = bytes.fromhex("ee 03 54 01 a3 f0 a3 f0 22")
    assert image.count(mode_initialization) == 1
    mode_offset = image.index(mode_initialization)
    assert mode_offset == 0x1913
    image[mode_offset : mode_offset + 4] = bytes.fromhex("74 01 00 00")

    # The S6C1 controller-mode command is sent through this bridge. Route it
    # to the stock unknown-command handler so saved/active mode cannot change.
    assert image[0x391C:0x391F] == bytes.fromhex("02 19 38")
    image[0x391C:0x391F] = bytes.fromhex("02 3d f4")

    # Entry mode is fixed above and the only dispatch to the mode setter is
    # rejected. Reclaim that unreachable setter, retaining the adjacent
    # startup, USB descriptor, readback and reconnect helpers.
    start, end = 0x1938, 0x197E
    expected = bytes.fromhex(
        "b4 4d 40 90 82 15 e0 70 37 90 82 1e e0 ff a3 e0 70 2e "
        "ef 54 fe 70 29 90 81 90 e0 6f 60 1f ef 23 fe 90 81 8f "
        "e0 4e 44 80 a2 d0 b3 92 e6 79 03 12 39 e2 50 0c e5 f0 "
        "03 54 01 90 81 90 f0 02 3a 00 02 3a 82 02 3d f4"
    )
    assert image[start:end] == expected
    # Conservative byte-level check covers all absolute 8051 calls and jumps,
    # including potential instructions at unaligned offsets.
    for address in range(0x3F3E):
        op = image[address]
        target = None
        if op in (0x02, 0x12):
            target = int.from_bytes(image[address + 1:address + 3], 'big')
        elif op & 0x1F in (0x01, 0x11):
            target = ((address + 2) & 0xF800) | ((op & 0xE0) << 3) | image[address + 1]
        assert target is None or not (start <= target < end) or start <= address < end, hex(address)
    image[start:end] = b'\xff' * (end - start)

    return bytes(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_work", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()

    image = build_entry_fixed(args.legacy_work.resolve())
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(address, 255) for address in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
    assert image[0x1913:0x1917] == bytes.fromhex("74 01 00 00")
    assert image[0x391C:0x391F] == bytes.fromhex("02 3d f4")
    print(f"Non-FF application bytes: {sum(byte != 0xFF for byte in image[:0x3F40])}")
