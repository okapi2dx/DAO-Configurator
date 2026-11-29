"""PC-only selection and activation of the latest fine timing record."""

from build_quadrature_probe import assemble
from build_fine_record_reader import RECORD_READ

RESTORE_ENTRY = 0x4200


def build_fine_record_restore(entry: int = RESTORE_ENTRY, reader_entry: int = RECORD_READ,
                              *, defaults_initialized: bool = False,
                              distinguish_read_failure: bool = False) -> bytes:
    # Result A: 0/1 selected slot, FF migrated older settings, FE ambiguous.
    # The reader validates records into two separate staging buffers.
    # ACALL is valid when both call sites and the reader share a 2 KiB page.
    if entry >> 11 == reader_entry >> 11 == (entry + 16) >> 11:
        reader = bytes((0x11 | ((reader_entry >> 3) & 0xe0), reader_entry & 0xff)).hex(' ')
    else:
        reader = (b'\x12' + reader_entry.to_bytes(2, 'big')).hex(' ')
    migrate = "74 ff 22" if defaults_initialized else """
        90 80 30 e0 75 f0 64 a4
        90 81 61 f0 a3 e5 f0 f0
        a3 74 0f f0 7e 07 e4
    default_button:
        a3 f0 de @default_button
        74 ff 22
    """
    first_status = '70 @ambiguous\n        33 c0 e0' if distinguish_read_failure else 'e4 33 c0 e0'
    second_status = 'd0 07 70 @ambiguous\n        ef' if distinguish_read_failure else 'd0 e0'
    apply = '''f5 f0 8f 00 7c 61 7a 0a 12 3d c7 e5 f0 22''' if distinguish_read_failure else '''
        f5 f0 7c 61 7e 0a
    next:
        8f 82 e0 8c 82 f0
        0f 0c de @next
        e5 f0 22'''
    return assemble(entry, f"""
        79 04 7e 80 {reader}
        {first_status}
        79 12 7e 8e {reader}
        {second_status}
        70 @first_valid
        50 @migrate
        80 @second
    first_valid:
        50 @first
        75 82 81 e0 f5 f0
        75 82 8f e0 c3 95 f0
        60 @ambiguous
        64 80 60 @ambiguous
        20 e7 @second
    first:
        7f 82 e4 80 @apply
    second:
        7f 90 74 01
    apply:
        {apply}
    ambiguous:
        74 fe 22
    migrate:
        {migrate}
    """)

