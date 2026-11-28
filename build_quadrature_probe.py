"""Build the SS001 four-edge decoder with USB SET_REPORT priority."""

import argparse
from pathlib import Path

from build_phase_probe import build_phase_probe, write_phase_hex


def assemble(origin, source):
    code = bytearray()
    labels = {}
    branches = []
    for line in source.splitlines():
        if not (line := line.split(';', 1)[0].strip()):
            continue
        if line.endswith(':'):
            labels[line[:-1]] = len(code)
            continue
        instruction, _, target = line.partition(' @')
        code.extend(bytes.fromhex(instruction))
        if target:
            branches.append((len(code), target))
            code.append(0)
    for offset, target in branches:
        distance = labels[target] - offset - 1
        if not -128 <= distance <= 127:
            raise ValueError(f'branch out of range at {origin + offset:04x}')
        code[offset] = distance & 255
    return bytes(code)


POLL = """
    20 44 @resume        ; Skip the OEM alternate input mode.
    20 31 @resume        ; SET_REPORT is armed, so leave the USB data stage alone.
    c0 e0 c0 d0 c0 f0 c0 82 c0 83
    e5 b0 54 18 c4
    30 e7 @low
    44 02
low:
    54 03 f5 f0         ; B = new phase; keep the caller's bank intact.
    90 80 32 e0
    b5 f0 @changed      ; No global interrupt mask while idle.
    80 @restore
changed:
    c0 a8 c2 af
    20 31 @unmask        ; Recheck after masking, in case USB armed during sampling.
    c0 10 c0 16 c0 17 75 d0 10
    ae e0 e5 f0 ff f0 ee ; Save old phase and publish new phase.
    20 e7 @restore_bank
    23 23 4f
    90 3b 8c 93        ; Translate (old << 2) | new, from the table.
    60 @restore_bank
    12 3d 7a
restore_bank:
    d0 17 d0 16 d0 10
unmask:
    d0 a8
restore:
    d0 83 d0 82 d0 f0 d0 d0 d0 e0
resume:
    20 cf @overflow    ; Execute the displaced OEM timer check.
    02 23 aa
overflow:
    02 23 de
"""


GATE = """
    ff                 ; R7 = +1 or -1.
    ef 30 e7 @positive
    90 80 33 e0 14 f0
    30 e7 @done
    a3 e0 04 60 @negative_accept
    90 80 33 e0 f4 c3 95 5d
    40 @done
    a3 74 ff f0
negative_accept:
    15 82 e4 f0
    12 3d 40
    22
positive:
    90 80 33 e0 04 f0
    60 @done
    20 e7 @done
    a3 e0 14 60 @positive_accept
    90 80 33 e0 d3 95 5d
    40 @done
    a3 74 01 f0
positive_accept:
    15 82 e4 f0
    12 3d 00
done:
    22
"""


def build_quadrature_probe(work):
    image = bytearray(build_phase_probe(work))

    def replace(address, expected, replacement):
        if len(expected) != len(replacement) or image[address:address + len(expected)] != expected:
            raise ValueError(f'unexpected source bytes at {address:04x}')
        image[address:address + len(expected)] = replacement

    def install(address, limit, code):
        if address + len(code) > limit:
            raise ValueError(f'routine exceeds reserved range at {address:04x}')
        replace(address, b'\xff' * len(code), code)

    def patch(address, before, after):
        replace(address, bytes.fromhex(before), bytes.fromhex(after))

    install(0x3798, 0x3800, assemble(0x3798, POLL))
    install(0x3B8C, 0x3C00, bytes((0, 255, 1, 0, 1, 0, 0, 255, 255, 0, 0, 1, 0, 1, 255, 0)))
    install(0x3D7A, 0x3DF0, assemble(0x3D7A, GATE))

    # The OEM INT1 path retains its timing, flags and non-axis work.
    # Only the main-loop phase decoder applies movement to the axis.
    patch(0x23A7, '20 cf 34', '02 37 98')
    patch(0x1A15, '02 3d 00', '02 1a 31')
    patch(0x1AB5, '02 3d 40', '02 1a d1')
    for first, last, destination in ((0x3D00, 0x3D40, '02 1a 31'), (0x3D40, 0x3D7A, '02 1a d1')):
        address = image.index(bytes.fromhex(destination), first, last)
        patch(address, destination, '22 00 00')

    # Reset both the OEM gate and the phase decoder's independent gate.
    install(0x3A24, 0x3A60, bytes.fromhex(
        'c0 e0 c0 82 c0 83 e4 f5 6a f5 6d 90 80 33 f0 a3 f0 d0 83 d0 82 d0 e0 22'))
    patch(0x3A1B, '75 6a 00 75 6d 00', '12 3a 24 00 00 00')
    patch(0x2CC8, 'e4 f5 6a f5 6d', '12 3a 24 e4 00')

    # Preserve all relative branches in the restore code and initialize history.
    boot = 0x3E80
    boot_end = image.index(bytes.fromhex('02 35 6f'), boot, 0x3F40) + 3
    init = image.index(bytes.fromhex('90 80 30 74 14 f0 a3 e4 f0'), boot, boot_end) + 9
    state = bytes.fromhex('a3 74 ff f0 a3 e4 f0 a3 f0')
    original = bytes(image[init:boot_end])
    replace(init, original + b'\xff' * len(state), state + original)

    patch(0x433, '54 96', '56 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_quadrature_probe(args.legacy_work.resolve()), args.destination)

