"""PC-only 8051 loader for one candidate fine-timing EEPROM record."""

from build_quadrature_probe import assemble

RECORD_READ = 0x4100


def build_fine_record_reader(entry: int = RECORD_READ) -> bytes:
    # R1=EEPROM offset; R6=XDATA low address for the 14-byte staging region.
    # On success carry is set and staging holds the complete valid record.
    # On failure it remains only staging; no live setting is modified.
    return assemble(entry, """
        ee c0 e0 75 f0 0e
    read:
        e9 f8 12 3a c6 50 @unwind
        75 83 81 8e 82 f0
        09 0e d5 f0 @read
        d0 e0 ff f5 82
        e0 b4 a9 @bad
        a3 a3 e0 c3 94 d1 a3 e0 94 07
        ; Subtract 2001; carry is set exactly for gain <= 2000.
        50 @bad
    crc:
        8f 82 7e 0c 12 3a 8c
        e0 6a 70 @bad
        a3 e0 6b 70 @bad
        d3 22
    unwind:
        d0 e0
    bad:
        c3 22
    """)

