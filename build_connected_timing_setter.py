"""Connect the fine timing setter to the CRC-checked USB path, PC-only."""

from pathlib import Path

from build_compact_setup_probe import build_compact_setup_probe
from build_quadrature_probe import assemble


def build_connected_timing_setter(work: Path) -> bytes:
    image = bytearray(build_compact_setup_probe(work))

    def place(address, limit, source):
        code = assemble(address, source)
        if len(code) > limit - address or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied SET_REPORT code space at {address:04x}')
        image[address:address + len(code)] = code

    # Tag T is handled only after existing frame CRC, reserved-byte and
    # 0..2000 range validation. The other tags retain original dispatch.
    if image[0x3DF0:0x3DF4] != bytes.fromhex('90 82 14 e0'):
        raise ValueError('legacy dispatch moved')
    image[0x3DF0:0x3DF4] = bytes.fromhex('02 39 06 00')

    # Internal jumps are AJMP, with all targets in the same 2 KiB page.
    place(0x3906, 0x3911, """
        90 82 14 e0 b4 54 @legacy
        01 45              ; New tag: parse selector at 3845.
    legacy:
        a1 f4              ; Original dispatcher at 3DF4, ACC unchanged.
    """)
    place(0x3845, 0x385F, """
        90 82 15 e0 b4 09 00 40 @read
        41 82              ; Selector >=9: stall.
    read:
        ff 90 82 1e e0 fe a3 e0 fd
        21 11
    """)
    place(0x3911, 0x391F, """
        ef 60 @gain
        bd 00 @bad         ; Non-gain accepts only a single-byte value.
        a1 c7
    bad:
        41 82
    gain:
        e1 2f
    """)
    place(0x3DC7, 0x3DD2, """
        24 62 f5 82 75 83 80 ee f0
        41 00
    """)
    # Use a short pointer update after the tag dispatch. Fraction restart is
    # shared with this path only; no write to other live timing settings.
    place(0x3F2F, 0x3F40, '90 80 61 ee f0 a3 ed f0 61 df')
    place(0x3BDF, 0x3BE8, '90 80 72 e4 f0 a3 f0 41 00')
    return bytes(image)

