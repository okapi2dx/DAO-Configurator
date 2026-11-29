"""Share the fixed setup key between the SETUP and OUT entry points."""

from pathlib import Path

from build_packed_timing_probe import build_packed_timing_probe
from build_quadrature_probe import assemble


def build_compact_setup_probe(work: Path) -> bytes:
    image = bytearray(build_packed_timing_probe(work))
    begin, end = 0x3806, 0x385F
    guard = bytes.fromhex(
        'e5 4c 64 00 60 03 02 38 c7 e5 4d 64 03 60 03 02 38 c7 '
        'e5 4e 64 00 60 03 02 38 c7 e5 4f 64 00 60 03 02 38 c7 '
        'e5 50 64 40 60 03 02 38 c7 e5 51 64 00 60 03 02 38 c7 '
        'e5 af 64 80 60 03 02 38 c7 e5 4a b4 21 03 02 38 b9 '
        'e5 4a 64 a1 60 03 02 38 c7 e5 4b 64 01 60 03 02 38 c7')
    if image[begin:end] != guard or image[0x38FE:0x3906] != bytes((0x21,9,0,3,0,0,64,0)):
        raise ValueError('SETUP frame or shared setup key moved')
    code = assemble(begin, """
        c0 d0 c0 82 c0 83 c0 08
        78 4c 90 39 00
    next:
        e4 93 66 70 @restore
        a3 08 b8 52 @next
    restore:
        d0 08 d0 83 d0 82 d0 d0
        70 @fallback
        e5 af 64 80 70 @fallback
        e5 4a b4 21 @read
        02 38 b9
    read:
        64 a1 70 @fallback
        e5 4b 64 01 70 @fallback
        02 38 5f
    fallback:
        02 38 c7
    """)
    if len(code) > end - begin:
        raise ValueError('SETUP code exceeds its original area')
    image[begin:end] = code.ljust(end - begin, b'\xff')
    return bytes(image)

