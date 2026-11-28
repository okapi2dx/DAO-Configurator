"""Place both EEPROM restore routines in the reserved erased ROM tail."""

from pathlib import Path

from build_fine_record_reader import build_fine_record_reader
from build_fine_record_restore import build_fine_record_restore
from build_resident_record_writer import build_resident_record_writer


READER_ENTRY = 0x3F39
RESTORE_ENTRY = READER_ENTRY + len(build_fine_record_reader(READER_ENTRY))
REGION_END = 0x3FF4


def build_resident_record_restore(work: Path) -> bytes:
    image = bytearray(build_resident_record_writer(work))
    reader = build_fine_record_reader(READER_ENTRY)
    restore = build_fine_record_restore(RESTORE_ENTRY, READER_ENTRY)
    code = reader + restore
    if READER_ENTRY + len(code) > REGION_END:
        raise ValueError('restore routines exceed ROM tail')
    if image[READER_ENTRY:REGION_END] != b'\xff' * (REGION_END - READER_ENTRY):
        raise ValueError('ROM tail is no longer erased')
    image[READER_ENTRY:READER_ENTRY + len(code)] = code
    return bytes(image)
