"""Build and verify the REV9654 SS001 A/B phase diagnostic HEX."""

import argparse
from pathlib import Path

from build_persistent_gain_probe import build_persistent_gain_probe
from verify_oem_integration import load_hex
from verify_persistent_gain import verify


BASE_HEX = Path(__file__).parent / 'build/persistent-gain-9653/SS001_GAIN_DEADZONE_9653_DIAGNOSTIC.hex'


def build_phase_probe(work: Path) -> bytes:
    image = bytearray(build_persistent_gain_probe(work))
    previous = load_hex(BASE_HEX)
    if any(image[address] != value for address, value in previous.items()):
        raise ValueError('REV9653 base HEX differs from the generated firmware')

    start = 0x3883
    end = 0x38B9
    padding = bytes.fromhex('7e 3a e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    if image[start:end] != padding.ljust(end - start, b'\xff'):
        raise ValueError('unexpected GET response tail')

    # Sample P3 once. P3.3 becomes bit 1 (A), P3.4 becomes bit 0 (B).
    # DPTR still points at the EP0 FIFO after emitting the gain byte.
    sample = bytes.fromhex('e5 b0 54 18 c4 30 e7 02 44 02 54 03 f0')
    # The extra byte occupies the first previous padding byte.
    response = sample + bytes.fromhex('7e 39') + padding[2:]
    if len(response) > end - start:
        raise ValueError('phase response exceeds existing firmware space')
    image[start:end] = response.ljust(end - start, b'\xff')
    image[0x433:0x435] = bytes.fromhex('54 96')
    return bytes(image)


def write_phase_hex(image: bytes, destination: Path) -> None:
    lines = []
    for line in BASE_HEX.read_bytes().splitlines(keepends=True):
        record = bytes.fromhex(line.rstrip()[1:].decode('ascii'))
        if record[3] != 0:
            lines.append(line)
            continue
        address = int.from_bytes(record[1:3], 'big')
        body = record[:4] + image[address:address + record[0]]
        checksum = bytes((-sum(body) & 255,))
        ending = line[len(line.rstrip()):]
        lines.append(b':' + (body + checksum).hex().upper().encode('ascii') + ending)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(b''.join(lines))
    if load_hex(destination) != {address: image[address] for address in load_hex(BASE_HEX)}:
        raise ValueError('phase HEX round trip failed')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    work = args.legacy_work.resolve()
    verify(work, builder=build_phase_probe, phase=True)
    write_phase_hex(build_phase_probe(work), args.destination)


