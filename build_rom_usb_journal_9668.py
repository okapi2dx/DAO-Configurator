"""REV9668: isolate independent flags from the USB receive DMA mirror."""
from pathlib import Path
from build_rom_usb_journal import build_rom_usb_journal
from verify_oem_integration import load_hex
from build_phase_probe import write_phase_hex


def build_rom_usb_journal_9668(work: Path) -> bytes:
    image = bytearray(build_rom_usb_journal(work))

    def patch(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        assert len(old) == len(new) and image[address:address+len(old)] == old, hex(address)
        image[address:address+len(new)] = new

    # The second journal read buffer is only used during startup. Its first
    # two bytes (818E/818F) were hardware-qualified in REV9665 and are never
    # touched by the runtime writer, which stages a single record at 8180.
    for address in (0x3890, 0x3d39):
        patch(address, '90 80 35', '90 81 8e')
    for address in (0x3898, 0x3a40, 0x3cb5):
        patch(address, '90 80 36', '90 81 8f')
    patch(0x3c93, '24 33 f5 82 75 83 80', '24 8c f5 82 75 83 81')

    # Legacy flag values are loaded before the fine journal. Copy them to
    # the newly reusable buffer after selecting the journal and its metadata.
    # Use two audited unused tails, with a tail jump to preserve stack depth.
    patch(0x3c14, 'ff '*10, '90 80 35 e0 fe a3 e0 02 3b bd')
    patch(0x3bbd, 'ff '*9, '90 81 8f f0 15 82 ee f0 22')
    assert image[0x3ea2:0x3ea6] == bytes.fromhex('d0 f0 d0 94')
    assert image[0x3eec:0x3ef0] == b'\xff'*4
    image[0x3ea2:0x3eef] = bytes.fromhex('12 3c 14') + image[0x3ea2:0x3eec]
    # The relocated journal-reader continuation moves by exactly three bytes.
    at = image.index(bytes.fromhex('02 3e c3'), 0x0540, 0x056f)
    patch(at, '02 3e c3', '02 3e c6')
    patch(0x433, '67 96', '68 96')
    return bytes(image)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    image = build_rom_usb_journal_9668(args.legacy_work.resolve())
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(address, 255) for address in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
