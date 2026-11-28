"""ROM-oriented integration: share startup, publish legacy settings directly."""
from pathlib import Path
from build_usb_journal_integration import build_usb_journal_integration
from build_quadrature_probe import assemble


def build_optimized_usb_journal(work: Path) -> bytes:
    image = bytearray(build_usb_journal_integration(work))

    def install(start, end, source):
        data = assemble(start, source)
        if len(data) > end - start:
            raise ValueError(f'optimized routine exceeds {start:04x}..{end:04x}')
        image[start:end] = data.ljust(end - start, b'\xff')

    # The fine journal is authoritative. Re-reading the obsolete gain and
    # flags on every fine save was redundant and cleared the digital latch.
    assert image[0x3a00:0x3a03] == bytes.fromhex('12 3e 6f')
    image[0x3a00:0x3a03] = b'\x00' * 3
    image[0x3e6f:0x3e80] = b'\xff' * 0x11
    image[0x3c50:0x3c60] = b'\xff' * 0x10
    image[0x3c2c:0x3c50] = b'\xff' * 0x24
    image[0x3e49:0x3e6f] = b'\xff' * 0x26

    # Legacy D/R writes are already read-back verified. Apply their value
    # directly and clear movement/hold state, including the fine remainder.
    install(0x3c05, 0x3c21, """
        e9 70 @flag
        ee 54 3f 12 3a 10 02 3a 00
    flag:
        02 47 00
    """)
    install(0x4700, 0x4730, """
        e9 24 33 f5 82 75 83 80 ee 54 01 f0
        90 81 74 e4 f0
        12 3a 24 02 3b df
    """)

    # All four old EEPROM bytes use the same marker/parity/range validation.
    # R4 = exclusive bound, R6 = default, R0 = EEPROM offset.
    install(0x3a5d, 0x3a72, """
        12 3a c6 50 @default
        30 e7 @default
        30 d0 @default
        54 3f c3 9c 50 @default
        2c 22
    default:
        ee 22
    """)

    # One startup wrapper replaces the two consecutive register-save frames.
    # The normal OEM continuation and all pre-existing runtime defaults stay.
    install(0x3c60, 0x3caf, '02 45 00')
    image[0x3e80:0x3ef0] = b'\xff' * 0x70
    install(0x4500, 0x4640, """
        c0 a8 c2 af c0 e0 c0 d0 75 d0 00
        c0 00 c0 01 c0 02 c0 03 c0 04 c0 05 c0 06 c0 07
        c0 82 c0 83 c0 94 c0 f0
        75 5d 00
        90 80 30 74 14 f0 a3 e4 f0 a3 74 ff f0
        a3 e4 f0 a3 f0 a3 f0 a3 f0 a3 f0
        e5 af 64 80 70 @defaults
        78 00 7c 33 7e 00 12 3a 5d f5 5d
        78 01 7c 15 7e 14 12 3a 5d 90 80 30 f0
        79 02 7c 02 7e 00
    flags:
        e9 f8 12 3a 5d ff e9 24 33 f5 82 75 83 80 ef f0
        09 b9 04 @flags
    defaults:
        90 81 60 7e 15 e4
    clear:
        f0 a3 de @clear
        90 80 30 e0 75 f0 64 a4
        90 81 61 f0 a3 e5 f0 f0 a3 74 0f f0
        e5 af 64 80 70 @locked
        12 42 00
        b4 ff @validity
        90 81 9a 74 04 f0 a3 e4 f0
        80 @return
    validity:
        b4 fe @selected
    locked:
        90 81 9a e4 f0 80 @return
    selected:
        70 @second
        90 81 81 e0 04 fe 74 12 80 @metadata
    second:
        90 81 8f e0 04 fe 74 04
    metadata:
        90 81 9a f0 a3 ee f0
    return:
        d0 f0 d0 94 d0 83 d0 82
        d0 07 d0 06 d0 05 d0 04 d0 03 d0 02 d0 01 d0 00
        d0 d0 d0 e0 d0 a8 02 35 6f
    """)
    return bytes(image)

