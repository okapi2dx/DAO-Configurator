"""PC-only setter for individual fine gain and timing USB fields."""

from build_quadrature_probe import assemble


SETTING_ENTRY = 0x4040


# Raw SET_REPORT payload retains the S6C1 header and CRC. Tag T selects
# these new settings. The following byte selects 0=gain, 1=hold, 2..8=B1..B7.
# Value is LE at payload offsets 16 and 17. Call only after CRC validation.
# Return carry set on a valid live update, clear on failure. No EEPROM I/O.
def build_timing_setter() -> bytes:
    return assemble(SETTING_ENTRY, """
        90 82 15 e0 b4 09 00 50 @reject
        ff
        90 82 1e e0 fe a3 e0 fd
        ef 60 @gain
        ed 70 @reject
        ef 24 62 f5 82 75 83 80 ee f0
        d3 22
    gain:
        ed b4 07 @other_high
        ee b4 d1 00 50 @reject
        80 @save_gain
    other_high:
        50 @reject
    save_gain:
        90 80 61 ee f0 a3 ed f0
        90 80 72 e4 f0 a3 f0
        d3 22
    reject:
        c3 22
    """)

