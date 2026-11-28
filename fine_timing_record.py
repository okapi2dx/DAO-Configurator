"""Offline record layout and verified save for the fine gain/timing settings."""

from binascii import crc_hqx
from struct import Struct
from typing import NamedTuple


DEFAULT_HOLD_MS = 15
MARKER = 0xA9
PAYLOAD = Struct('<HB7B')
RECORD_BYTES = 1 + 1 + PAYLOAD.size + 2


class TimingSettings(NamedTuple):
    gain_milli: int
    hold_ms: int
    debounce_ms: tuple[int, ...]


def migrate_gain(legacy_tenths: int | None) -> TimingSettings:
    """Preserve an existing 0.1-step gain on first use of the new record."""
    if legacy_tenths is None:
        legacy_tenths = 20
    if not 0 <= legacy_tenths <= 20:
        raise ValueError('invalid legacy gain')
    return TimingSettings(legacy_tenths * 100, DEFAULT_HOLD_MS, (0,) * 7)


def encode(settings: TimingSettings, sequence: int) -> bytes:
    gain, hold, debounce = settings
    if (not 0 <= gain <= 2000 or not 0 <= hold <= 255 or len(debounce) != 7
            or any(not 0 <= value <= 255 for value in debounce) or not 0 <= sequence <= 255):
        raise ValueError('setting or sequence out of range')
    record = bytes((MARKER, sequence)) + PAYLOAD.pack(gain, hold, *debounce)
    return record + crc_hqx(record, 0xFFFF).to_bytes(2, 'little')


def decode(record: bytes) -> tuple[TimingSettings, int]:
    if (len(record) != RECORD_BYTES or record[0] != MARKER
            or int.from_bytes(record[-2:], 'little') != crc_hqx(record[:-2], 0xFFFF)):
        raise ValueError('invalid record')
    gain, hold, *debounce = PAYLOAD.unpack(record[2:-2])
    if gain > 2000:
        raise ValueError('gain out of range')
    return TimingSettings(gain, hold, tuple(debounce)), record[1]


def newest(slots: tuple[bytes, bytes]) -> tuple[int, TimingSettings, int] | None:
    valid = []
    for index, record in enumerate(slots):
        try:
            settings, sequence = decode(record)
        except ValueError:
            continue
        valid.append((index, settings, sequence))
    if len(valid) < 2:
        return next(iter(valid), None)
    delta = (valid[1][2] - valid[0][2]) & 255
    if delta in (0, 128):
        raise ValueError('ambiguous journal ordering')
    return valid[1] if delta < 128 else valid[0]


def save(read, write, settings: TimingSettings) -> bool:
    """Verify bytes and commit last. The storage callbacks address logical slots."""
    slots = tuple(bytes(read(slot, offset) for offset in range(RECORD_BYTES)) for slot in (0, 1))
    current = newest(slots)
    if current is None:
        target, sequence = 0, 0
    else:
        index, saved, sequence = current
        if settings == saved:
            return True
        target, sequence = 1 - index, (sequence + 1) & 255
    record = encode(settings, sequence)
    for offset, byte in ((0, 0), *enumerate(record[1:], start=1), (0, MARKER)):
        write(target, offset, byte)
        if read(target, offset) != byte:
            return False
    return bytes(read(target, offset) for offset in range(RECORD_BYTES)) == record

