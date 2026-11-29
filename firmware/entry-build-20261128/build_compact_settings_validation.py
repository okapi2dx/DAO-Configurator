"""Compact the value/CRC checks before dispatching EEPROM and live settings."""

from pathlib import Path

from build_connected_timing_setter import build_connected_timing_setter
from build_quadrature_probe import assemble


def build_compact_settings_validation(work: Path) -> bytes:
    image = bytearray(build_connected_timing_setter(work))
    start, end = 0x3991, 0x39FC
    original = bytes.fromhex(
        '90 82 18 e0 64 74 60 03 02 3a 82 a3 e0 64 01 60 03 02 3a 82 '
        'a3 e0 54 fc 60 03 02 3a 82 a3 e0 c3 94 33 40 03 02 3a 82 '
        '90 82 1f e0 c3 94 08 40 03 02 3a 82 e0 b4 07 0c '
        '90 82 1e e0 c3 94 d1 40 03 02 3a 82 '
        '90 82 20 7e 2c e0 60 03 02 3a 82 a3 de f7 '
        '90 82 0e 7e 3e 12 3a 8c e0 6a 60 03 02 3a 82 '
        'a3 e0 6b 60 03 02 3a 82 02 3d f0')
    if image[start:end] != original:
        raise ValueError('expected numeric validation and CRC region moved')
    code = assemble(start, """
        90 82 18 e0 64 74 70 @reject
        a3 e0 64 01 70 @reject
        a3 e0 54 fc 70 @reject
        a3 e0 c3 94 33 50 @reject
        90 82 1f e0 c3 94 08 50 @reject
        e0 b4 07 @reserved
        90 82 1e e0 c3 94 d1 50 @reject
    reserved:
        90 82 20 7e 2c
    check_reserved:
        e0 70 @reject
        a3 de @check_reserved
        90 82 0e 7e 3e 12 3a 8c
        e0 6a 70 @reject
        a3 e0 6b 70 @reject
        a1 f0
    reject:
        41 82
    """)
    image[start:end] = code.ljust(end - start, b'\xff')
    return bytes(image)

