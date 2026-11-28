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
            extra_dense=False,
            reuse_short_descriptor=True,
        )
    )

    # The startup routine normally copies the saved mode into both runtime
    # mode bytes. Write 1 to both bytes so every boot selects IIDX Entry.
    mode_initialization = bytes.fromhex("ee 03 54 01 a3 f0 a3 f0 22")
    assert image.count(mode_initialization) == 1
    mode_offset = image.index(mode_initialization)
    assert mode_offset == 0x1914
    image[mode_offset : mode_offset + 4] = bytes.fromhex("74 01 00 00")

    # The S6C1 controller-mode command is sent through this bridge. Route it
    # to the stock unknown-command handler so saved/active mode cannot change.
    assert image[0x391C:0x391F] == bytes.fromhex("02 19 39")
    image[0x391C:0x391F] = bytes.fromhex("02 3d f4")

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
    assert image[0x1914:0x1918] == bytes.fromhex("74 01 00 00")
    assert image[0x391C:0x391F] == bytes.fromhex("02 3d f4")
    print(f"Non-FF application bytes: {sum(byte != 0xFF for byte in image[:0x3F40])}")
