"""Offline experimental 1 ms raw-button history; not hardware qualified."""
import argparse
from pathlib import Path
from build_entry_fixed_966a import build_entry_fixed
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from verify_oem_integration import load_hex


def build(work):
    image = bytearray(build_entry_fixed(work))

    def put(start, end, code, expected=None):
        assert len(code) <= end - start
        assert image[start:end] == (expected if expected is not None else b'\xff' * (end-start))
        image[start:end] = code.ljust(end-start, b'\xff')

    # Speculative XRAM 81a0..81b1 is NOT hardware-qualified. Interrupts are
    # masked while a slot is updated so USB GET cannot observe half a record.
    scan = assemble(0x1938, '''
        c0 a8 c2 af c0 e0 c0 82 c0 83 e8 c0 e0 ef c0 e0
        78 92 e6 54 7f ff 90 81 b1 e0 6f
        60 @restore
        ef f0 15 82 e0 04 f0 54 07 23 44 a0 f5 82
        ef f0 a3 78 94 e6 f0
    restore:
        d0 e0 ff d0 e0 f8 d0 83 d0 82 d0 e0 d0 a8 02 3d ab
    ''')
    put(0x1938, 0x197e, scan)
    assert image[0x2425:0x2428] == bytes.fromhex('12 3d ab')
    image[0x2425:0x2428] = bytes.fromhex('12 19 38')

    # Feature report: existing 21 bytes, marker c7, raw, tick, sequence,
    # eight [raw,tick] entries, then 23 zero bytes. Wire length stays 64.
    first = bytes.fromhex('90 81 90 e0 ff a3 e0 90 ff dc cf f0 ef f0 74 c7 f0 02 1d 98')
    old = bytes.fromhex('90 81 90 e0 ff a3 e0 90 ff dc cf f0 ef f0 7e 2b e4 02 38 a6')
    put(0x1d66, 0x1d7a, first, old)
    middle = assemble(0x1d98, '''
        ec c0 e0 e8 c0 e0
        78 92 e6 f0 78 94 e6 f0
        90 81 b0 e0 90 ff dc f0
        7c a0 7e 10
    copy:
        75 83 81 8c 82 e0 90 ff dc f0 0c
        de @copy
        02 19 87
    ''')
    put(0x1d98, 0x1dc3, middle)
    put(0x1987, 0x199b, bytes.fromhex('d0 e0 f8 d0 e0 fc 7e 17 e4 02 38 a6'))
    assert image[0x38a3:0x38a6] == bytes.fromhex('02 1d 66')
    assert len(scan) == 67 and len(middle) <= 43
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    if 'EXPERIMENT' not in args.destination.name.upper():
        parser.error('experimental output filename must contain EXPERIMENT')
    image = build(args.legacy_work.resolve())
    write_phase_hex(image, args.destination)
    data = load_hex(args.destination)
    assert bytes(data.get(i, 255) for i in range(0x4000)) == image[:0x4000]
    print('Experimental ROM non-FF bytes:', sum(b != 255 for b in image[:0x3f40]))
