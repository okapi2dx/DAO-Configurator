"""PC-only integration of configurable hold and B1-B7 debounce.

Inputs in fixture XDATA are scan counts. This builder does not export a
flashable HEX while the hardware clock and this RAM range are unqualified.
"""

from pathlib import Path

from build_hold_debounce_core import DEBOUNCE_SCAN, build_timing_core
from build_quadrature_probe import assemble
from build_settings_compaction_probe import build_compact_release


def build_timing_integration(work: Path) -> bytes:
    image = bytearray(build_compact_release(work))

    def patch(address, old, new):
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected firmware at {address:04x}')
        image[address:address + len(new)] = new

    def place(address, end, data):
        if address + len(data) > end or image[address:end] != b'\xff' * (end - address):
            raise ValueError(f'occupied timing code space at {address:04x}')
        patch(address, b'\xff' * len(data), data)

    # Filter once after the normal input scan, even if USB is busy. Preserve
    # the caller's bank and use bank 3 for the seven-key loop's temporaries.
    debounce = build_timing_core()[DEBOUNCE_SCAN]
    scan = 0x3D6C + len(debounce)
    place(0x3D6C, 0x3DD2, debounce + bytes.fromhex(
        'c0 e0 c0 d0 c0 82 c0 83 75 d0 18 78 92 e6 12 3d 6c '
        'd0 83 d0 82 d0 d0 d0 e0 02 32 3f'))
    patch(0x2425, bytes.fromhex('12 32 3f'), b'\x12' + scan.to_bytes(2, 'big'))

    # Only B1–B7 are replaced in the USB report. Preserve B8 and the entire
    # original high button byte (apart from existing digital B13/B14 logic).
    at = image.index(bytes.fromhex('78 92 e6 f0'), 0x3CAF, 0x3CF1)
    patch(at, bytes.fromhex('78 92 e6 f0'), bytes.fromhex('12 3e 27 00'))
    place(0x3E27, 0x3E49, bytes.fromhex(
        '78 92 e6 54 80 f8 90 80 60 e0 48 90 ff dc f0 22'))

    # Keep the existing direction byte at 8037. The configurable hold
    # duration and remaining time are fixture XDATA at 8050 and 8051.
    latch = assemble(0x3A40, """
        90 80 36 e0 60 @analog
        ef 30 e7 @clockwise
        74 20 80 @start
    clockwise:
        74 10
    start:
        02 3b cb
    analog:
        02 3d 00
    """)
    old = bytes.fromhex('90 80 36 e0 60 0d a3 ef 30 e7 04 74 2f 80 02 74 1f f0 22 02 3d 00')
    patch(0x3A40, old, latch.ljust(len(old), b'\xff'))
    place(0x3BCB, 0x3BE8, assemble(0x3BCB, """
        f5 f0
        90 80 50 e0 70 @armed
        04
    armed:
        a3 f0
        90 80 37 e5 f0 f0 22
    """))
    timer = assemble(0x3DD2, """
        90 80 51 e0 60 @clear
        14 f0 80 @done
    clear:
        90 80 37 f0
    done:
        d0 83 d0 82 d0 e0 22
    """)
    old = bytes.fromhex('90 80 37 e0 60 07 14 f0 54 0f 70 01 f0 d0 83 d0 82 d0 e0 22')
    patch(0x3DD2, (old + b'\xff' * (0x3DF0 - 0x3DD2 - len(old))),
          timer.ljust(0x3DF0 - 0x3DD2, b'\xff'))
    return bytes(image)

