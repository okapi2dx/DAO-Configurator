"""PC-only 0.001-resolution sensitivity on the REV9662 motion path.

XDATA 8053..8056 is owned by the CPU fixture. A real firmware build needs
qualified storage, the USB protocol, and migration from the one-byte gain.
"""

from pathlib import Path

from build_quadrature_probe import assemble
from build_settings_compaction_probe import build_compact_release

START = 0x3D6C
LIMIT = 0x3DD2


# Signed remainder in [-999,999]. An accepted sensor transition adds or
# subtracts the configured value, normalizes by 1000, and wraps the X axis.
# No generic 16-bit division: only zero, one or two whole counts are possible.
GAIN = """
    ef a2 e7           ; Carry captures the direction from bank-2 R7.
    90 80 53 e0 fe a3 e0 ff
    50 @add_remainder
    12 3d 00           ; Signed gain.
add_remainder:
    a3 e0 2e fe a3 e0 3f ff
    75 f0 01 78 00    ; Sign in B; whole counts in R0.
    30 e7 @reduce
    12 3d 00
    75 f0 ff
reduce:
    ee c3 94 e8 f5 82
    ef 94 03 40 @finish
    ff ae 82
    e8 25 f0 f8
    80 @reduce
finish:
    30 f7 @store
    12 3d 00
store:
    90 80 55 ee f0 a3 ef f0
    e8 78 8b 26 f6 22
"""

NEGATE = bytes.fromhex('e4 c3 9e fe e4 9f ff 22')


def build_milli_gain_probe(work: Path) -> bytes:
    baseline = build_compact_release(work)
    image = bytearray(baseline)
    gain = assemble(START, GAIN)
    old_gain = bytes.fromhex(
        'ef a2 e7 90 80 30 e0 50 02 f4 04 fe a3 e0 2e 30 e7 11 f4 04 '
        '75 f0 0a 84 fe e5 f0 f4 04 f0 ee f4 04 80 09 75 f0 0a 84 fe '
        'e5 f0 f0 ee 78 8b 26 f6 22')
    if image[0x3D00:0x3D00 + len(old_gain)] != old_gain:
        raise ValueError('original gain calculation moved')
    if image[START:LIMIT] != b'\xff' * (LIMIT - START) or len(gain) > LIMIT - START:
        raise ValueError('insufficient empty ROM for 16-bit gain test')

    # Only the analog branch is redirected. Keep the digital latch and
    # adjacent phase reset intact.
    address = image.index(bytes.fromhex('02 3d 00'), 0x3A40, 0x3A56)
    image[address:address + 3] = b'\x02' + START.to_bytes(2, 'big')
    image[0x3D00:0x3D00 + len(old_gain)] = NEGATE.ljust(len(old_gain), b'\xff')
    image[START:START + len(gain)] = gain
    return bytes(image)



def build_milli_timing_probe(work: Path) -> bytes:
    from build_hold_debounce_integration import build_timing_integration

    image = bytearray(build_timing_integration(work))

    def code(address, limit, source, expected=None):
        expected = expected if expected is not None else b'\xff' * (limit - address)
        data = assemble(address, source)
        if len(data) > limit - address or image[address:limit] != expected:
            raise ValueError(f'occupied shared timing/gain space at {address:04x}')
        image[address:limit] = data.ljust(limit - address, b'\xff')

    # The timing code occupies the large continuous pocket. Put the
    # sensitivity helpers in smaller pockets and pack the main loop into the
    # former gain routine plus the relocated phase-reset helper.
    initial = GAIN.split('reduce:')[0].replace('12 3d 00', '12 3d e7')
    baseline = build_compact_release(work)
    code(0x3D00, 0x3D38, initial + """
    reduce:
        12 3c f1 50 @whole
        02 3e 37
    whole:
        e8 25 f0 f8
        80 @reduce
    """, baseline[0x3D00:0x3D38])
    code(0x3DE7, 0x3DF0, NEGATE.hex(' '))
    code(0x3CF1, 0x3D00, """
        ee c3 94 e8 f5 82
        ef 94 03 40 @return
        ff ae 82
    return:
        22
    """)
    code(0x3E37, 0x3E49, """
        30 f7 @store
        12 3d e7
    store:
        90 80 55 ee f0 a3 ef f0
        02 3c 21
    """)
    code(0x3C21, 0x3C2C, 'e8 78 8b 26 f6 22')
    code(0x3A56, 0x3A5D, '90 80 32 74 ff f0 22')
    if image[0x3BF6:0x3BF9] != bytes.fromhex('12 3d 31'):
        raise ValueError('phase-reset call moved')
    image[0x3BF6:0x3BF9] = bytes.fromhex('12 3a 56')
    return bytes(image)
