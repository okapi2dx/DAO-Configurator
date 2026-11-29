"""Build REV9659 without staging reserved SET_REPORT bytes in runtime RAM."""

import argparse
from pathlib import Path

from build_digital_probe import build_digital_probe
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble


def build_isolated_settings_probe(work: Path) -> bytes:
    image = bytearray(build_digital_probe(work))

    def patch(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(new)] = new

    def place(address, limit, source):
        code = assemble(address, source)
        if address + len(code) > limit or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied code space at {address:04x}')
        image[address:address + len(code)] = code

    # On hardware the reserved receive range can overlap the lower XDATA
    # holding live gain, A/B history, reverse, digital mode and button hold.
    # Drain every USB byte, but only stage the prefix and trailing CRC.
    setup = image.index(bytes.fromhex('75 db 00 75 dd 00 7c 0e 7e 40'), 0x3930, 0x3960)
    patch(setup, '75 db 00 75 dd 00 7c 0e 7e 40', '12 3c 50 00 00 00 00 00 00 00')
    place(0x3C50, 0x3C60, '75 db 00 75 dd 00 7c 0e 7e 40 7d 00 22')

    drain = image.index(bytes.fromhex('90 ff dc e0 75 83 82 8c 82 f0 0c de f3'), 0x3940, 0x3960)
    patch(drain, '90 ff dc e0 75 83 82 8c 82 f0 0c de f3', '90 ff dc e0 12 3a 5d 00 00 00 0c de f3')
    place(0x3A5D, 0x3A72, """
        bc 20 00 40 @store
        bc 4c 00 50 @store
        4d fd 22            ; Accumulate any nonzero reserved byte in R5.
    store:
        75 83 82 8c 82 f0 22
    """)

    reserved = image.index(bytes.fromhex('90 82 20 7e 2c e0 60 03 02 3a 82 a3 de f7'), 0x39c0, 0x39f0)
    patch(reserved, '90 82 20 7e 2c e0 60 03 02 3a 82 a3 de f7',
          'ed 60 03 02 3a 82 00 00 00 00 00 00 00 00')

    # CRC still covers all 62 bytes. After validating the reserved bytes as
    # zero, feed zero for those positions without reading the runtime RAM.
    patch(0x3A90, 'e0 6b fb a3', '12 3c f1 a3')
    place(0x3CF1, 0x3D00, """
        be 2d 00 50 @read
        e4 80 @mix
    read:
        e0
    mix:
        6b fb 22
    """)
    patch(0x433, '58 96', '59 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_isolated_settings_probe(args.legacy_work.resolve()), args.destination)

