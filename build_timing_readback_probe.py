"""Expose the ten fine gain/timing bytes in the PC-only feature report."""

from pathlib import Path

from build_usb_compaction_probe import build_usb_compaction_probe


def build_timing_readback_probe(work: Path) -> bytes:
    image = bytearray(build_usb_compaction_probe(work))

    def place(address: int, limit: int, instructions: str) -> None:
        data = bytes.fromhex(instructions)
        if address + len(data) > limit or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied readback allocation at {address:04x}')
        image[address:address + len(data)] = data

    # Feature bytes 9..18 (after the existing fields): gain LE, hold, B1..B7.
    place(0x3906, 0x391F, '7c 53 7e 02 12 39 7c 7c 50 7e 01 12 39 7c 7c 61 7e 07 12 39 7c 22')
    # R4 indexes XDATA 0x80xx. Continue writing the same EP0 FIFO.
    place(0x397C, 0x3991, '75 83 80 8c 82 e0 90 ff dc f0 0c de f3 22')

    start, end = 0x38A0, 0x38B9
    old = bytes.fromhex('7e 37 e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    if image[start:end] != old.ljust(end - start, b'\xff'):
        raise ValueError('feature padding moved')
    new = bytes.fromhex('12 39 06 7e 2d') + old[2:]
    image[start:end] = new.ljust(end - start, b'\xff')
    return bytes(image)

