"""Compact fixed USB SET_REPORT checks in the combined settings prototype."""

from pathlib import Path

from build_milli_gain_probe import build_milli_timing_probe
from build_quadrature_probe import assemble


def build_usb_compaction_probe(work: Path) -> bytes:
    image = bytearray(build_milli_timing_probe(work))

    def rewrite(start, end, old, source, table):
        if image[start:end] != old:
            raise ValueError(f'unexpected USB receive code at {start:04x}')
        address = start + len(assemble(start, source.format(table='00 00')))
        compiled = assemble(start, source.format(table=f'{address >> 8:02x} {address & 255:02x}'))
        code = compiled + table
        if len(code) > end - start:
            raise ValueError('compact receive check exceeds original region')
        image[start:end] = code.ljust(end - start, b'\xff')

    # For non-Configurator reports the stock USB handler still sees the
    # same PSW, DPTR, R0 and accumulator value on entry.
    start, end = 0x38D7, 0x391F
    setup_key = bytes((0x21, 0x09, 0, 3, 0, 0, 0x40, 0))
    original = b''.join(
        bytes((0xE5, register, 0x64, value, 0x60, 3, 0x02, 0x3A, 0x89))
        for register, value in zip(range(0x4A, 0x52), setup_key))
    rewrite(start, end, original, """
        c0 d0 c0 82 c0 83 c0 08
        78 4a 90 {table}
    next:
        e4 93 66 70 @restore
        a3 08 b8 52 @next
    restore:
        d0 08 d0 83 d0 82 d0 d0
        70 @stock_usb
        02 39 1f
    stock_usb:
        02 3a 89
    """, setup_key)

    # The staged command signature must be S6C1 followed by 01 01. The
    # original header tail, numeric fields and CRC checks stay in place.
    start, end = 0x3958, 0x3991
    signature = b'S6C1\x01\x01'
    original = bytes.fromhex('90 82 0e') + b''.join(
        bytes((0xE0, 0x64, value, 0x60, 3, 0x02, 0x3A, 0x82, 0xA3)) for value in signature)
    rewrite(start, end, original, """
        78 0e 79 00
    next:
        90 {table} e9 93 fd
        75 83 82 88 82 e0 6d 70 @bad
        08 09 b9 06 @next
        02 39 91
    bad:
        02 3a 82
    """, signature)
    return bytes(image)

