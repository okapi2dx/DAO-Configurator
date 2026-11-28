"""Build REV9660, restoring saved turntable settings after USB writes."""

import argparse
from pathlib import Path

from build_isolated_settings_probe import build_isolated_settings_probe
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble


def build_restore_settings_probe(work: Path) -> bytes:
    image = bytearray(build_isolated_settings_probe(work))

    def patch(address, before, after):
        old, new = bytes.fromhex(before), bytes.fromhex(after)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(new)] = new

    def place(address, limit, source):
        data = assemble(address, source)
        if address + len(data) > limit or image[address:limit] != b'\xff' * (limit - address):
            raise ValueError(f'occupied code space at {address:04x}')
        image[address:address + len(data)] = data

    # Reuse the original boot EEPROM logic under the USB handler's IRQ mask.
    # Keep the state initialization in the boot path and share the gain loader.
    boot_start = image.index(bytes.fromhex('90 80 30 74 14 f0 a3 e4 f0'), 0x3E80, 0x3EF0)
    boot_end = image.index(bytes.fromhex('12 3c 2c 12 3e 49 d0 94'), boot_start, 0x3EF0)
    boot = bytes.fromhex('90 80 31 e4 f0 a3 74 ff f0 a3 e4 f0 a3 f0 12 3e 6f')
    # The existing boot epilogue is directly after the shared restore calls.
    epilogue = boot_end + 6
    gain_loader = boot_start + len(boot) + 2
    image[boot_start:epilogue] = (
        boot + bytes((0x80, epilogue - gain_loader))
    ).ljust(epilogue - boot_start, b'\xff')
    place(gain_loader, epilogue, """
        78 01 12 3a c6 50 @default
        30 e7 @default
        30 d0 @default
        54 3f b4 15 00 40 @store
    default:
        74 14
    store:
        90 80 30 f0 22
    """)

    place(0x3E6F, 0x3E80, f"""
        e5 af b4 80 @done
        12 {gain_loader >> 8:02x} {gain_loader & 255:02x}
        12 3c 2c
        12 3e 49
    done:
        22
    """)

    # The control transfer may disturb live XDATA before the CPU drains it.
    # Use verified EEPROM contents to restore the complete configuration and
    # re-baseline the decoder before acknowledging a valid setting write.
    patch(0x3A00, '75 db 10 75 dd 00 75 f9 00 d0 94 d0 a8 02 36 c6',
                  '12 3e 6f 75 db 10 75 dd 00 75 f9 00 02 3b f6 00')
    place(0x3BF6, 0x3C00, '12 3d 38 d0 94 d0 a8 02 36 c6')
    place(0x3D38, 0x3D40, '90 80 32 74 ff f0 22')

    # Restore the settings after a rejected data stage as well, before
    # propagating the original stall response to the host.
    patch(0x3A82, 'd0 94 d0 a8 02 37 5e', '02 3b df 00 00 00 00')
    place(0x3BDF, 0x3BE8, '12 3e 6f 02 3f 2f')
    place(0x3F2F, 0x3F40, '12 3d 38 d0 94 d0 a8 02 37 5e')

    patch(0x433, '59 96', '60 96')
    return bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    write_phase_hex(build_restore_settings_probe(args.legacy_work.resolve()), args.destination)

