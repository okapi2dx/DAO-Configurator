"""Build REV9658 with saved analog/digital mode and rotation reversal."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from build_reverse_probe import build_reverse_probe


def build_digital_probe(work: Path) -> bytes:
    image = bytearray(build_reverse_probe(work))

    def patch(address, before, after):
        old, new = bytes.fromhex(before), bytes.fromhex(after)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected firmware at {address:04x}')
        image[address:address + len(new)] = new

    def install(start, end, code):
        data = assemble(start, code)
        if start + len(data) > end:
            raise ValueError(f'routine exceeds space at {start:04x}')
        image[start:start + len(data)] = data

    def empty(start, end, code):
        if image[start:end] != b'\xff' * (end - start):
            raise ValueError(f'occupied firmware space at {start:04x}')
        install(start, end, code)

    # Keep the two settings in separate EEPROM bytes. The existing format is
    # unchanged. The report tag chooses offset 2 (reverse) or 3 (digital).
    patch(0x3DF0,
          '90 82 14 e0 b4 47 03 02 3e 10 b4 52 03 02 3b 9c 90 82 1b e0 02 3c 00' + ' ff' * 9,
          '90 82 14 e0 b4 47 03 02 3e 10 79 02 b4 52 03 02 3b 9c b4 44 04 09 02 3b 9c 90 82 1b e0 02 3c 00')
    patch(0x3B9C, '90 82 1f e0 70 35', '90 82 1f e0 70 35')
    install(0x3B9C, 0x3BE8, """
        90 82 1f e0 70 @fail
        90 82 1e e0 b4 02 00 50 @fail
        44 80 a2 d0 b3 92 e6 fe fd e9 f8 12 3a e3
        50 @fail
        e9 f8 12 3a c6 50 @fail
        6e 70 @fail
        e9 24 33 f5 82 75 83 80 ee 54 01 f0
        12 3a 24
        90 80 31 e4 f0
        02 3a 00
    fail:
        02 3a 82
    """)

    # Initialize the digital latch along with the existing movement gate when
    # settings are changed. Leave the persisted mode byte intact.
    patch(0x3A24, 'c0 e0 c0 82 c0 83', 'c0 e0 c0 82 c0 83')
    install(0x3A24, 0x3A60, """
        c0 e0 c0 82 c0 83 e4 f5 6a f5 6d 90 80 33 f0 a3 f0
        90 80 37 f0
        d0 83 d0 82 d0 e0 22
    """)

    # Restore digital mode into 0x8036 and clear the direction/hold at 0x8037.
    empty(0x3E49, 0x3E80, """
        90 80 36 e4 f0 a3 f0
        e5 af 64 80 70 @done
        78 03 12 3a c6 50 @done
        30 e7 @done
        30 d0 @done
        54 3f b4 02 00 50 @done
        90 80 36 f0
    done:
        22
    """)
    head = bytes.fromhex('12 3c 2c')
    finish = bytes.fromhex('d0 94 d0 83 d0 82 d0 07 d0 05 d0 04 d0 03 d0 02 d0 00 d0 d0 d0 e0 d0 a8 02 35 6f')
    old = head + finish
    boot = image.index(old, 0x3E80, 0x3EF0)
    patch(boot, (old + b'\xff' * 3).hex(), (head + bytes.fromhex('12 3e 49') + finish).hex())

    # Add mode after reverse in the fixed-length feature report.
    old_tail = bytes.fromhex('7e 38 e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    tail = image.index(old_tail, 0x3890, 0x38B9)
    new_tail = bytes.fromhex('90 80 36 e0 90 ff dc f0 7e 37') + old_tail[2:]
    patch(tail, (old_tail + b'\xff' * 8).hex(), new_tail.hex())

    # Accepted steps either update the analog axis or set the digital latch.
    # The high nibble is the button, the low nibble is the hold countdown.
    empty(0x3A40, 0x3A60, """
        90 80 36 e0 60 @analog
        a3 ef 30 e7 @clockwise
        74 2f 80 @store
    clockwise:
        74 1f
    store:
        f0 22
    analog:
        ef 20 e7 @negative
        02 3d 00
    negative:
        02 3d 40
    """)
    for original in ('12 3d 00', '12 3d 40'):
        address = image.index(bytes.fromhex(original), 0x3D7A, 0x3DF0)
        patch(address, original, '12 3a 40')

    # Tick the hold once per existing main-loop timer overflow. Keep the
    # displaced OEM timer/loop instructions and their caller context intact.
    patch(0x23DE, 'c2 cf 78 94 06', '12 3b e8 00 00')
    empty(0x3BE8, 0x3C00, """
        c2 cf 78 94 06
        c0 e0 c0 82 c0 83
        02 3d d2
    """)
    empty(0x3DD2, 0x3DF0, """
        90 80 37 e0 60 @done
        14 f0 54 0f 70 @done
        f0
    done:
        d0 83 d0 82 d0 e0 22
    """)

    # Preserve the standard five-byte joystick packet and every non-TT bit.
    # Digital mode advertises centered X and uses only the reserved B13/B14 bits.
    patch(0x360E, '78 8b e6', '02 3c af')
    empty(0x3CAF, 0x3D00, """
        c0 a8 c2 af c0 f0
        90 80 36 e0 f5 f0 60 @axis
        74 7f 80 @axis_ready
    axis:
        78 8b e6
    axis_ready:
        90 ff dc f0 e4 f0
        78 92 e6 f0
        e5 f0 60 @buttons
        90 80 37 e0 54 30 f5 f0
        78 93 e6 54 cf 45 f0
        90 ff dc 80 @send
    buttons:
        78 93 e6
    send:
        f0 e4 f0 d0 f0 d0 a8 22
    """)
    patch(0x433, '57 96', '58 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_digital_probe(args.legacy_work.resolve()), args.destination)

