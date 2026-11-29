"""Build REV9661 with the known boot path and post-save EEPROM readback."""

import argparse
from pathlib import Path

from build_digital_probe import build_digital_probe
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble


def build_boot_preserved_settings_probe(work: Path) -> bytes:
    baseline = build_digital_probe(work)
    image = bytearray(baseline)
    modified = set()

    def patch(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(new)] = new
        modified.update(range(address, address + len(new)))

    def place(address, limit, source):
        data = assemble(address, source)
        if address + len(data) > limit or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied code space at {address:04x}')
        patch(address, (b'\xff' * len(data)).hex(), data.hex())

    # Called only after a valid settings frame has been written and verified.
    # The original boot path and the malformed-frame stall path stay intact.
    patch(0x3A00, '75 db 10 75 dd 00 75 f9 00 d0 94 d0 a8 02 36 c6',
                  '12 3e 6f 75 db 10 75 dd 00 75 f9 00 02 3b f6 00')
    place(0x3E6F, 0x3E80, """
        e5 af b4 80 @done
        12 3a 5d
        12 3c 2c
        12 3e 49
    done:
        22
    """)

    # Restore gain from the existing tagged EEPROM byte. This is a separate
    # helper; the corresponding boot code is deliberately left as-is.
    place(0x3A5D, 0x3A72, """
        78 01 12 3a c6 50 @default
        30 e7 @default
        30 d0 @default
        02 3c 50
    default:
        74 14
        02 3c 59
    """)
    place(0x3C50, 0x3C60, """
        54 3f b4 15 00 40 @store
        74 14
    store:
        90 80 30 f0 22
    """)

    # Re-sample the starting phase when the scan resumes after the USB write.
    place(0x3BF6, 0x3C00, '12 3d 38 d0 94 d0 a8 02 36 c6')
    place(0x3D38, 0x3D40, '90 80 32 74 ff f0 22')

    patch(0x433, '58 96', '61 96')
    changed = {i for i, (before, after) in enumerate(zip(baseline, image)) if before != after}
    if not changed <= modified:
        raise ValueError('unexpected change outside the successful setting path')
    for start, end in ((0, 0x433), (0x435, 0x3A00), (0x3E80, 0x4000)):
        if image[start:end] != baseline[start:end]:
            raise ValueError(f'protected boot/USB bytes changed from {start:04x}')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_boot_preserved_settings_probe(args.legacy_work.resolve()), args.destination)

