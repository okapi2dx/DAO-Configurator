"""Offline AT24C128 dual-slot model. Physical EEPROM offsets are unqualified.

The caller supplies two eight-byte slots. Updating a record writes the other
slot, preserving the last known valid slot until commit verification succeeds.
"""

from dataclasses import dataclass

from tt_codec import RECORD_SIZE, TTSettings, decode, encode


@dataclass(frozen=True)
class JournalState:
    settings: TTSettings
    sequence: int
    active_slot: int


def _decode_slot(data: bytes, index: int) -> JournalState | None:
    try:
        settings, sequence = decode(data)
        return JournalState(settings, sequence, index)
    except ValueError:
        return None


def recover(first: bytes, second: bytes) -> JournalState | None:
    """Choose the newer valid slot with an eight-bit wraparound counter.

    Sequence gaps of exactly 128 are ambiguous and fail closed to slot zero.
    A caller must not use this model for arbitrary multi-writer sequences.
    """
    if len(first) != RECORD_SIZE or len(second) != RECORD_SIZE:
        raise ValueError("slots must each contain exactly 8 bytes")
    a = _decode_slot(first, 0)
    b = _decode_slot(second, 1)
    if a is None:
        return b
    if b is None:
        return a
    advance = (b.sequence - a.sequence) & 0xFF
    return b if 0 < advance < 128 else a


def stage(settings: TTSettings, first: bytes, second: bytes) -> tuple[int, bytes]:
    """Return (inactive slot number, complete replacement record).

    The caller must write the record, read it back, and verify before reporting
    success. This function never performs an EEPROM write.
    """
    current = recover(first, second)
    inactive = 0 if current is None else 1 - current.active_slot
    sequence = 0 if current is None else (current.sequence + 1) & 0xFF
    return inactive, encode(settings, sequence)


def verified_commit(settings: TTSettings, expected: bytes, actual: bytes) -> bool:
    if expected != actual:
        return False
    try:
        saved, _ = decode(actual)
    except ValueError:
        return False
    return saved == settings
