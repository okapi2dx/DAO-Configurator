"""Offline prototype for four TT settings. Wire mapping is not yet approved."""

from dataclasses import dataclass

MARKER = 0xD5
VERSION = 1
RECORD_SIZE = 8


@dataclass(frozen=True)
class TTSettings:
    sensitivity: int
    deadzone: int
    hold_ms: int
    digital: bool
    reverse: bool = False


def checksum(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (0x07 if crc & 0x80 else 0)) & 0xFF
    return crc


def encode(settings: TTSettings, sequence: int = 0) -> bytes:
    if type(settings.sensitivity) is not int or not 1 <= settings.sensitivity <= 10:
        raise ValueError("sensitivity must be 1..10")
    if type(settings.deadzone) is not int or not 0 <= settings.deadzone <= 50:
        raise ValueError("deadzone must be 0..50")
    if type(settings.hold_ms) is not int or not 0 <= settings.hold_ms <= 255:
        raise ValueError("hold_ms must be 0..255")
    if type(settings.digital) is not bool:
        raise ValueError("digital must be boolean")
    if type(settings.reverse) is not bool:
        raise ValueError("reverse must be boolean")
    if type(sequence) is not int or not 0 <= sequence <= 255:
        raise ValueError("sequence must be 0..255")
    body = bytes((MARKER, VERSION, sequence, settings.sensitivity,
                  settings.deadzone, settings.hold_ms, int(settings.digital) | (int(settings.reverse) << 1)))
    return body + bytes((checksum(body),))


def decode(record: bytes) -> tuple[TTSettings, int]:
    if len(record) != RECORD_SIZE or record[:2] != bytes((MARKER, VERSION)):
        raise ValueError("invalid marker, version or length")
    if checksum(record[:-1]) != record[-1]:
        raise ValueError("checksum mismatch")
    if record[6] not in (0, 1, 2, 3):
        raise ValueError("unsupported mode flags")
    settings = TTSettings(record[3], record[4], record[5], bool(record[6] & 1), bool(record[6] & 2))
    encode(settings, record[2])
    return settings, record[2]
