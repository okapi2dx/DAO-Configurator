"""PC-only 8051 routine for committing one prevalidated timing record."""

from build_quadrature_probe import assemble

ENTRY = 0x4000


def build_record_writer() -> bytes:
    # R1 selects the inactive logical slot offset. The prevalidated 14-byte
    # record is staged at XDATA 0x8180. Both slots are within the EEPROM
    # page already used by the four older single-byte settings. This is a
    # proposed placement in the emulator, not a qualified hardware allocation.
    return assemble(ENTRY, """
        e4
        12 40 24
        50 @reject         ; Invalidate before overwriting any body byte.
        7e 81
    body:
        09                 ; R1 is preserved by the existing I2C primitives.
        90 81 80 8e 82 e0
        12 40 24 50 @reject
        0e be 8e @body
        e9 24 f3 f9
        74 a9 02 40 24   ; Commit the sequence/CRC only after full verification.
    reject:
        c3 22
    """).ljust(0x24, b'\xff') + assemble(0x4024, """
        c0 e0 fd e9 f8
        12 3a e3 50 @unwind
        e9 f8 12 3a c6 50 @unwind
        d0 f0 65 f0 70 @reject
        d3 22
    unwind:
        d0 f0
    reject:
        c3 22
    """)
