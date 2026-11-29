"""Compact, PC-only EEPROM alternative for the eight one-byte timing settings."""

from build_quadrature_probe import assemble

SAVE_ENTRY = 0x4300
LOAD_ENTRY = 0x4340


def build_compact_timing_storage() -> dict[int, bytes]:
    # The alternative uses eight individually written bytes. Erased settings
    # map to hold=15 and debounce=0. This does not claim CRC or torn-byte
    # protection; the serial byte write is verified before changing live RAM.
    save = assemble(SAVE_ENTRY, """
        ef 24 03 f9
        ef b4 01 @debounce
        ee 64 f0 80 @write
    debounce:
        ee f4
    write:
        12 39 e2 50 @done
        e9 24 5f f5 82 75 83 81 ee f0 d3
    done:
        22
    """)
    # Existing EEPROM helpers preserve R1 and R6. Publish all eight only
    # after every serial read succeeds; use the existing staging RAM.
    load = assemble(LOAD_ENTRY, """
        79 04 7e 80
    read:
        e9 f8 12 3a c6 50 @failed
        b9 04 @debounce
        64 f0 80 @stage
    debounce:
        f4
    stage:
        75 83 81 8e 82 f0
        09 0e be 88 @read
        7e 80 7c 63
    copy:
        8e 82 e0 8c 82 f0
        0e 0c be 88 @copy
        d3 22
    failed:
        c3 22
    """)
    return {SAVE_ENTRY: save, LOAD_ENTRY: load}

