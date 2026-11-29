from pathlib import Path
from build_rom_usb_journal_9668 import build_rom_usb_journal_9668
from build_phase_probe import write_phase_hex
from verify_oem_integration import load_hex

IDENTITIES = {'default': (0xFEED, 0x0000), 'entry': (0x1CCF, 0x1018)}

def build_identity(work, mode):
    image = bytearray(build_rom_usb_journal_9668(work))
    assert image[0x427:0x429] == bytes.fromhex('12 01')
    assert image[0x42f:0x433] == bytes.fromhex('cf 1c 48 80')
    vid, pid = IDENTITIES[mode]
    image[0x42f:0x433] = vid.to_bytes(2, 'little') + pid.to_bytes(2, 'little')
    return bytes(image)

if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description='Build static USB identity test images; no runtime switching.')
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    base = build_rom_usb_journal_9668(args.legacy_work)
    for mode, (vid, pid) in IDENTITIES.items():
        image = build_identity(args.legacy_work, mode)
        assert all(a == b for i, (a,b) in enumerate(zip(base,image)) if not 0x42f <= i < 0x433)
        path = args.destination / f'SS001_9668_{mode.upper()}_IDENTITY_TEST.hex'
        write_phase_hex(image, path)
        exported = load_hex(path)
        assert bytes(exported.get(i,255) for i in range(0x4000)) == image[:0x4000]
        print(f'{mode}: {vid:04X}:{pid:04X} {path.resolve()}')
