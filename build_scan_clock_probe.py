"""Expose the OEM input scan counter in a read-only REV9663 diagnostic."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_settings_compaction_probe import build_compact_release


def build_scan_clock_probe(work: Path) -> bytes:
    image = bytearray(build_compact_release(work))
    start, end = 0x38A0, 0x38B9
    tail = bytes.fromhex('7e 37 e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    if image[start:end] != tail.ljust(end - start, b'\xff'):
        raise ValueError('unexpected feature report tail')
    # Read the existing OEM scan count at upper IRAM 0x94. The OEM increments
    # it at the start of each C8.7 scan. No new runtime state is allocated.
    response = bytes.fromhex('78 94 e6 f0 7e 36') + tail[2:]
    image[start:end] = response.ljust(end - start, b'\xff')
    if image[0x433:0x435] != bytes.fromhex('62 96'):
        raise ValueError('unexpected baseline revision')
    image[0x433:0x435] = bytes.fromhex('63 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_scan_clock_probe(args.legacy_work.resolve()), args.destination)

