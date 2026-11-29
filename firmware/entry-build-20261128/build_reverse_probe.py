"""Build SS001 REV9657 with independently saved turntable direction."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import GATE, assemble, build_quadrature_probe


def build_reverse_probe(work: Path) -> bytes:
    image = bytearray(build_quadrature_probe(work))

    def patch(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(new)] = new

    def rewrite(start, end, old, new):
        if len(new) > end - start or image[start:end] != old.ljust(end - start, b'\xff'):
            raise ValueError(f'unexpected firmware space at {start:04x}')
        image[start:end] = new.ljust(end - start, b'\xff')

    # The direction setting swaps the signed transition before deadzone and gain.
    gate = GATE.replace('ef 30 e7 @positive', """90 80 35 e0 60 @direction_ready
    ef f4 04 ff
direction_ready:
    ef 30 e7 @positive""")
    rewrite(0x3D7A, 0x3DF0, assemble(0x3D7A, GATE), assemble(0x3D7A, gate))

    # Add reverse to the current DZP1 readback after the physical A/B sample.
    tail = bytes.fromhex('7e 39 e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    direction = bytes.fromhex('90 80 35 e0 90 ff dc f0 7e 38')
    rewrite(0x3890, 0x38B9, tail, direction + tail[2:])

    # The format is unchanged. Tag 'R' uses the low sensitivity byte for 0/1.
    dispatch = bytes.fromhex('90 82 14 e0 b4 47 03 02 3e 10 90 82 1b e0 02 3c 00')
    route = bytes.fromhex('90 82 14 e0 b4 47 03 02 3e 10 b4 52 03 02 3b 9c 90 82 1b e0 02 3c 00')
    rewrite(0x3DF0, 0x3E10, dispatch, route)

    # EEPROM offset 2 at 0x3F82 follows the existing deadzone and gain bytes.
    # Save and verify the same odd-parity format before applying direction.
    save = """
        90 82 1f e0 70 @fail
        90 82 1e e0 b4 02 00 50 @fail
        44 80 a2 d0 b3 92 e6 fe fd 78 02 12 3a e3
        50 @fail
        78 02 12 3a c6 50 @fail
        6e 70 @fail
        ee 54 01 90 80 35 f0
        12 3a 24
        90 80 31 e4 f0
        02 3a 00
    fail:
        02 3a 82
    """
    rewrite(0x3B9C, 0x3C00, b'', assemble(0x3B9C, save))

    # The boot helper runs with the original boot register save and IRQ mask.
    restore = """
        90 80 35 e4 f0
        e5 af 64 80 70 @done
        78 02 12 3a c6 50 @done
        30 e7 @done
        30 d0 @done
        54 3f b4 02 00 50 @done
        90 80 35 f0
    done:
        22
    """
    rewrite(0x3C2C, 0x3C60, b'', assemble(0x3C2C, restore))
    boot = bytes.fromhex('d0 94 d0 83 d0 82 d0 07 d0 05 d0 04 d0 03 d0 02 d0 00 d0 d0 d0 e0 d0 a8 02 35 6f')
    epilogue = image.index(boot, 0x3E80, 0x3F40)
    rewrite(epilogue, 0x3EF0, boot, bytes.fromhex('12 3c 2c') + boot)
    patch(0x433, '56 96', '57 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_reverse_probe(args.legacy_work.resolve()), args.destination)

