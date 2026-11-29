"""REV9665 RAM retention diagnostics on two previously sampled page-81 windows."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from build_timing_ram_probe import build_timing_ram_probe


def build_timing_ram_retention_probe(work: Path) -> bytes:
    image = bytearray(build_timing_ram_probe(work))

    def place(address, limit, source):
        code = assemble(address, source)
        if len(code) > limit - address or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied RAM diagnostic region at {address:04x}')
        image[address:address + len(code)] = code

    if image[0x3D7B:0x3D7E] != bytes.fromhex('75 83 80'):
        raise ValueError('RAM snapshot data page moved')
    image[0x3D7D] = 0x81

    # Dedicated tag P and marker A5 protect the bounded diagnostic command.
    # Reuse the existing CRC and reject non-byte seeds. Do not write EEPROM.
    if image[0x3DF0:0x3DF4] != bytes.fromhex('90 82 14 e0'):
        raise ValueError('legacy setting dispatch moved')
    image[0x3DF0:0x3DF4] = bytes.fromhex('02 3d b7 00')
    place(0x3DB7, 0x3DD2, """
        90 82 14 e0 b4 50 @legacy
        90 82 15 e0 64 a5 70 @reject
        c1 27              ; diagnostic at 3E27
    legacy:
        a1 f4              ; legacy dispatcher at 3DF4
    reject:
        41 82
    """)
    place(0x3E27, 0x3E49, """
        90 82 1f e0 70 @reject
        15 82 e0 ff
        7c 60 7e 15 12 3d 89
        7c 80 7e 1c 12 3d 89
        41 00              ; normal acknowledgement, no EEPROM write
    reject:
        41 82
    """)
    place(0x3D89, 0x3DA0, """
        90 81 00
    next:
        8c 82 ef 6c f0 0c de @next
        22
    """)
    if image[0x433:0x435] != bytes.fromhex('64 96'):
        raise ValueError('unexpected baseline USB revision')
    image[0x433:0x435] = bytes.fromhex('65 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_timing_ram_retention_probe(args.legacy_work.resolve()), args.destination)

