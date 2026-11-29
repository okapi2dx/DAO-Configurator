"""Compact the setting writers without touching boot or enumeration."""

import argparse
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from build_rom_compaction_probe import build_compact_gain_probe


def build_compact_settings_probe(work: Path) -> bytes:
    image = bytearray(build_compact_gain_probe(work))

    def rewrite(address, limit, expected, source):
        old = bytes.fromhex(expected)
        if image[address:limit] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        replacement = assemble(address, source)
        if address + len(replacement) > limit:
            raise ValueError(f'code exceeds range at {address:04x}')
        image[address:limit] = replacement.ljust(limit - address, b'\xff')

    # Keep the existing tag dispatcher. R1 identifies the EEPROM slot and
    # is preserved by the EEPROM bus helpers. Validate while in each entry.
    flags = """
        90 82 1f e0 70 @fail
        90 82 1e e0 b4 02 00 50 @fail
    write:
        44 80 a2 d0 b3 92 e6 fe fd
        e9 f8 12 3a e3 50 @fail
        e9 f8 12 3a c6 50 @fail
        6e 70 @fail
        02 3c 05
    fail:
        02 3a 82
    """
    write = 0x3B9C + len(bytes.fromhex('90 82 1f e0 70 3a 90 82 1e e0 b4 02 00 50 31'))
    jump = f'02 {write >> 8:02x} {write & 255:02x}'
    rewrite(0x3B9C, 0x3BDF,
        '90 82 1f e0 70 3a 90 82 1e e0 b4 02 00 50 31 '
        '44 80 a2 d0 b3 92 e6 fe fd e9 f8 12 3a e3 50 21 e9 f8 12 3a c6 50 1a '
        '6e 70 17 e9 24 33 f5 82 75 83 80 ee 54 01 f0 12 3a 24 '
        '90 80 31 e4 f0 02 3a 00 02 3a 82', flags)

    # Apply the live side effects only after the EEPROM byte matches. The
    # success path already reloads gain, reversal and digital mode from EEPROM.
    rewrite(0x3C00, 0x3C2C,
        '44 80 a2 d0 b3 92 e6 fe fd 78 00 12 3a e3 40 03 02 3a 82 78 00 12 3a c6 '
        '40 03 02 3a 82 6e 60 03 02 3a 82 ee 54 3f 12 3a 10 02 3a 00', f"""
        79 00 {jump}
        e9 70 @non_deadzone
        ee 54 3f 12 3a 10 02 3a 00
    non_deadzone:
        b4 01 @flags
        80 @fraction
    flags:
        12 3a 24
    fraction:
        90 80 31 e4 f0 02 3a 00
    """)
    rewrite(0x3E10, 0x3E49,
        '90 82 1f e0 70 30 90 82 1e e0 b4 15 00 50 27 44 80 a2 d0 b3 92 e6 fe fd '
        '78 01 12 3a e3 50 17 78 01 12 3a c6 50 10 6e 70 0d '
        'ee 54 3f 90 80 30 f0 a3 e4 f0 02 3a 00 02 3a 82', f"""
        90 82 1f e0 70 @fail
        90 82 1e e0 b4 15 00 50 @fail
        79 01 {jump}
    fail:
        02 3a 82
    """)
    return bytes(image)



def build_compact_motion_and_settings_probe(work: Path) -> bytes:
    baseline = build_compact_settings_probe(work)
    image = bytearray(baseline)
    start, old_start, limit = 0x3D38, 0x3D7A, 0x3DD2
    gate = assemble(start, """
        ff
        90 80 35 e0 60 @direction_ready
        ef f4 04 ff
    direction_ready:
        90 80 33 e0 2f f0
        60 @done
        6f 20 e7 @done     ; Pending sum still points the other way.
        a3 e0 6f 60 @accept
        15 82 e0
        30 e7 @compare
        f4 04              ; Convert negative pending count to magnitude.
    compare:
        d3 95 5d 40 @done ; A new direction must exceed the deadzone.
        a3 ef f0
    accept:
        15 82 e4 f0
        02 3a 40
    done:
        22
    """)
    skipped = bytes.fromhex('12 3d 7a')
    poll = baseline.index(skipped, 0x3798, 0x3800)
    if (baseline[start:old_start] != b'\xff' * (old_start - start)
            or len(gate) > limit - start):
        raise ValueError('unexpected rotation gate allocation')
    image[start:limit] = gate.ljust(limit - start, b'\xff')
    image[poll:poll + 3] = bytes.fromhex('12 3d 38')
    return bytes(image)


def build_compact_release(work: Path) -> bytes:
    image = bytearray(build_compact_motion_and_settings_probe(work))
    if image[0x433:0x435] != bytes.fromhex('61 96'):
        raise ValueError('unexpected base USB revision')
    image[0x433:0x435] = bytes.fromhex('62 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_compact_release(args.legacy_work.resolve()), args.destination)
