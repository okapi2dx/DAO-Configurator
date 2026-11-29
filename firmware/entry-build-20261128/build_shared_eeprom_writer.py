"""Share verified EEPROM byte writes between legacy and timing settings."""

from pathlib import Path

from build_compact_settings_validation import build_compact_settings_validation
from build_quadrature_probe import assemble


VERIFIED_WRITE = 0x39E2


def build_shared_eeprom_writer(work: Path) -> bytes:
    image = bytearray(build_compact_settings_validation(work))

    def patch(address, limit, expected, source):
        if image[address:limit] != expected:
            raise ValueError(f'unexpected write region at {address:04x}')
        new = assemble(address, source)
        if len(new) > limit - address:
            raise ValueError('verified write exceeds allocation')
        image[address:limit] = new.ljust(limit - address, b'\xff')

    # A=value, R1=EEPROM offset. Existing bus routines preserve R0 for
    # the readback address and preserve R1/R6 throughout. B receives the
    # original value so legacy callers can use it after a successful write.
    patch(VERIFIED_WRITE, 0x39FC, b'\xff' * (0x39FC - VERIFIED_WRITE), """
        c0 e0 fd e9 f8
        12 3a e3 50 @finish
        12 3a c6
    finish:
        d0 f0 50 @return
        65 f0 60 @return
        c3
    return:
        22
    """)
    old = bytes.fromhex('44 80 a2 d0 b3 92 e6 fe fd e9 f8 12 3a e3 50 0d '
                        'e9 f8 12 3a c6 50 06 6e 70 03 02 3c 05 02 3a 82')
    patch(0x3BAB, 0x3BC8, old[:-3], """
        44 80 a2 d0 b3 92 e6
        12 39 e2 50 @fail
        ae f0
        81 05
    fail:
        41 82
    """)
    return bytes(image)


def build_shared_record_commit() -> bytes:
    """Inactive slot offset in R1, full staged record at XDATA 8180."""
    return assemble(0x4000, """
        e4 12 39 e2 50 @reject
        7e 81
    body:
        09
        90 81 80 8e 82 e0
        12 39 e2 50 @reject
        0e be 8e @body
        e9 24 f3 f9
        74 a9 02 39 e2
    reject:
        c3 22
    """)

