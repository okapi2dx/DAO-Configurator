"""Integrated CPU reference. Extended code addresses are emulator-only."""

from pathlib import Path

from build_fine_record_reader import RECORD_READ, build_fine_record_reader
from build_fine_record_restore import RESTORE_ENTRY, build_fine_record_restore
from build_quadrature_probe import assemble
from build_resident_record_writer import build_resident_record_writer

SET_ENTRY = 0x4400
BOOT_ENTRY = 0x4500
LEGACY_GAIN_ENTRY = 0x3F2F
COPY_ENTRY = 0x3DC7


def build_usb_journal_integration(work: Path) -> bytes:
    image = bytearray(build_resident_record_writer(work))

    def place(address, code):
        if image[address:address + len(code)] != b'\xff' * len(code):
            raise ValueError(f'occupied reference code at {address:04x}')
        image[address:address + len(code)] = code

    def replace(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(old)] = new

    place(RECORD_READ, build_fine_record_reader())
    place(RESTORE_ENTRY, build_fine_record_restore(defaults_initialized=True))

    # The verified USB dispatch already checks the selector, CRC and value.
    # Keep the old validation paths and redirect both live-write entry points.
    replace(0x3911, 'ef 60 07 bd 00 02 a1 c7 41 82 e1 2f ff ff',
            'ef 60 03 bd 00 03 02 44 00 41 82 ff ff ff')
    replace(COPY_ENTRY, '24 62 f5 82 75 83 81 ee f0 41 00',
            '88 82 e0 8c 82 f0 08 0c da f6 22')
    replace(LEGACY_GAIN_ENTRY, '90 81 61 ee f0 a3 ed f0 61 df ff ff',
            '75 f0 64 a4 fe ad f0 7f 00 02 44 00')

    # R7=field, R6/R5=value. 819A/819B hold next slot and sequence;
    # 8180..818D is transaction staging. All lie in the tested RAM window.
    # No live data or journal metadata changes before verified commit.
    setter = assemble(SET_ENTRY, """
        90 81 9a e0 70 @available
        02 3a 82
    available:
        a3 e0 fc
        90 81 80 74 a9 f0 a3 ec f0
        78 61 7c 82 7a 0a
        12 3d c7
        ef 60 @gain
        24 83 f5 82 ee f0 80 @crc
    gain:
        75 82 82 ee f0 a3 ed f0
    crc:
        90 81 80 7e 0c 12 3a 8c ea f0 a3 eb f0
        90 81 9a e0 f9
        12 1a 18 40 @committed
        02 3a 82
    committed:
        90 81 9a e0 64 16 f0 a3 e0 04 f0
        78 82 7c 61 7a 0a
        12 3d c7
        90 82 14 e0 b4 47 @fine
        02 3b df
    fine:
        a3 e0 70 @success
        02 3b df
    success:
        02 3a 00
    """)
    place(SET_ENTRY, setter)

    # Boot saves R1/R6/B in addition to the original wrapper's saved registers.
    # Initialize runtime state and migration defaults even for ambiguous records.
    # Ambiguous records disable new saves until the ambiguity can be resolved.
    replace(0x3ECD, '12 3c 2c 12 3e 49', '12 45 00 00 00 00')
    boot = assemble(BOOT_ENTRY, """
        c0 01 c0 06 c0 f0
        12 3c 2c 12 3e 49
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
        d0 f0 d0 06 d0 01 22
    """)
    place(BOOT_ENTRY, boot)

    # Legacy integer gain writes share the fine journal rather than creating
    # a second independently mutable gain. Its range is still 0..20.
    replace(0x3E1F, '79 01 02 3b ab', '02 3f 2f ff ff')

    # Derive the backwards-compatible 0.1x GET byte from the authoritative
    # fine gain. Rounded down to match the integer representation.
    old_gain_get = bytes.fromhex('90 80 30 e0 90 ff dc f0')
    at = image.index(old_gain_get, 0x3860, 0x38B9)
    replace(at, old_gain_get.hex(), '12 46 40 90 ff dc f0 00')
    place(0x4640, assemble(0x4640, """
        90 81 61 e0 fe a3 e0 ff 7c 00
    divide:
        ee c3 94 64 fd ef 94 00 40 @done
        ff ed fe 0c 80 @divide
    done:
        ec 22
    """))

    # The stock updater reserves 3F40..3FFF. In particular 3F84..3F9F
    # contains data, not program storage. Keep the stock trailer untouched.
    # Never export this extended-address reference as a flashable HEX.
    return bytes(image)
