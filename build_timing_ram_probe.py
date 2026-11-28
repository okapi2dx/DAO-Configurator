"""Read-only snapshots of candidate runtime and staging XDATA on REV9664."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from build_scan_clock_probe import build_scan_clock_probe


def build_timing_ram_probe(work: Path) -> bytes:
    image = bytearray(build_scan_clock_probe(work))
    start, end = 0x3D6C, 0x3DD2
    if image[start:end] != b'\xff' * (end - start):
        raise ValueError('RAM reader allocation moved')
    emit = assemble(start, """
        7c 60 7e 15 12 3d 7b   ; 8060..8074 runtime state
        7c 80 7e 1c 12 3d 7b   ; 8080..809B EEPROM staging
        22
    next:
        75 83 80 8c 82 e0
        90 ff dc f0 0c de @next
        22
    """)
    image[start:start + len(emit)] = emit

    tail = bytes.fromhex('7e 36 e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    begin = image.index(tail, 0x38A0, 0x38B9)
    # No extra space in the original tail beyond one byte. Reuse a jump and
    # move the complete padding/EP0 tail into the existing free code space.
    old = tail.ljust(0x38B9 - begin, b'\xff')
    if image[begin:0x38B9] != old:
        raise ValueError('feature tail changed unexpectedly')
    finish = bytes.fromhex('12 3d 6c 7e 05') + tail[2:]
    image[0x3DA0:0x3DA0 + len(finish)] = finish
    image[begin:0x38B9] = bytes.fromhex('02 3d a0').ljust(len(old), b'\xff')
    image[0x433:0x435] = bytes.fromhex('64 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_timing_ram_probe(args.legacy_work.resolve()), args.destination)

