"""Build the keyboard capacity experiment on the analog-hold image. Offline only."""
import argparse
import hashlib
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "firmware/entry-build-20261128"))
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from verify_oem_integration import load_hex

BUILD = ROOT / "app/build"
BASE = BUILD / "DAO_SS001_BEEF_ANALOG_HOLD_EXPERIMENT.hex"
END = 0x3f40


def build():
    records = load_hex(BASE)
    base = bytes(records.get(i, 255) for i in range(65536))
    assert hashlib.sha256(base).hexdigest() == '2e0ae4a47f5b9bc077abe812ecba147d543cbe0c6f8edf9a5dfc47ec6094fc03'
    image = bytearray(base)

    def put(at, limit, source):
        code = assemble(at, source)
        assert at + len(code) <= limit, (hex(at), len(code), limit-at)
        image[at:limit] = code.ljust(limit-at, b'\xff')

    # Retire the old fixed TT key sequence. Both direction flags are consumed.
    put(0x2422, 0x2425, "12 21 82")
    image[0x2182:0x227f] = b'\xff' * 253
    put(0x2182, 0x2187, "c2 40 c2 41 22")

    # Existing digital direction latch/timer doubles as the keyboard TT source.
    put(0x2187, 0x2192, """
        90 81 ef e0 70 @done
        75 82 8f e0
        done:
        22
    """)
    for at in (0x3a40, 0x1567):
        put(at, at+4, "12 21 87 00")

    # Mode 1 sends a neutral gamepad report, including on a live mode change.
    put(0x360e, 0x3621, """
        90 81 ef e0 60 @pad
        90 ff dc e4 f0 f0 f0 f0 f0 22
        pad:
        02 3c af
    """)

    # 16 array elements on EP3. Use the accepted low seven buttons and the
    # two raw upper bytes for the remaining physical inputs. The direction
    # latch is separate from B13/B14 even when gamepad digital mode is set.
    put(0x2e58, 0x2eae, """
        30 3a @done
        e5 f4 20 e0 @done
        20 32 @done
        75 db 13 e4 f5 dd
        90 81 ef e0 70 @keys
        90 ff dc 7e 10
        clear:
        f0 de @clear
        send:
        75 fc 10 43 f4 01
        done:
        22
        keys:
        12 21 92 80 @send
    """)
    put(0x2192, 0x21e0, """
        78 92 e6 54 80 fe 90 81 60 e0 4e fe
        08 e6 54 3f ff
        90 80 37 e0 23 23 4f ff
        79 f0
        slot:
        ef c3 13 ff ee 13 fe e4
        50 @write
        75 83 81 89 82 e0
        write:
        90 ff dc f0 09 e9 70 @slot
        22
    """)
    # The old addressing helper always selected the upper 128 bytes. Give the
    # keyboard selectors C0..D0 access to the lower settings page. Preserve the
    # address calculation for all other selectors and leave the OEM tail alone.
    assert image[0x3abd:0x3ac0] == bytes.fromhex('e8 44 80')
    put(0x3abd, 0x3ac0, "12 21 ca")
    put(0x21ca, 0x21e0, """
        e8 b4 c0 00 40 @legacy
        b4 d1 00 50 @legacy
        54 7f 22
        legacy:
        44 80 22
    """)
    # One EEPROM byte per setting at 3f40..3f50 (model allocation).
    # Runtime 81ef=mode, 81f0..ff=slots. Erased slots get A..N/Right/Left.
    put(0x21e0, 0x2220, """
        79 c0
        next:
        e9 f8 12 3a c6 50 @default
        b9 c0 @key
        b4 02 00 40 @store
        80 @default
        key:
        b4 e8 00 40 @store
        default:
        e9 24 40 90 22 68 93
        store:
        f5 f0 e9 24 2f f5 82 75 83 81 e5 f0 f0
        09 b9 d1 @next
        02 16 d1
    """)
    put(0x29df, 0x29e2, "12 21 e0")

    # K feature frame, index 0=mode, 1..16=usage. Common CRC and verified
    # EEPROM write are shared with the existing settings path.
    put(0x3906, 0x390a, "02 22 20 00")
    put(0x2220, 0x2268, """
        90 82 14 e0 b4 4b @legacy
        a3 e0 b4 11 00 50 @bad
        24 c0 f9
        90 82 1f e0 70 @bad
        15 82 e0 b9 c0 @key
        b4 02 00 80 @check
        key:
        b4 e8 00
        check:
        50 @bad
        12 39 e2 50 @bad
        e9 24 2f f5 82 75 83 81 e5 f0 f0
        b9 c0 @ok
        12 3a 24
        ok:
        02 3a 00
        bad:
        02 3a 82
        legacy:
        02 39 0a
    """)
    image[0x2268:0x2279] = bytes([0, *range(4, 18), 0x4f, 0x50])

    # Preserve the existing 63-byte descriptor transfer length. Longer legal
    # HID item encodings describe the same unsigned values without padding.
    desc = bytes.fromhex("""
        05 01 09 06 a1 01 05 08 19 01 29 05 15 00 25 01
        75 01 95 05 91 02 75 03 95 01 91 01
        06 07 00 1a 00 00 2a e7 00 16 00 00 26 e7 00
        36 00 00 46 e7 00 56 00 00 65 00 76 08 00 96 10 00 81 00 c0
    """)
    assert len(desc) == 63, len(desc)
    image[0x501:0x540] = desc
    for at in (0x47b, 0x4e8):
        image[at+6:at+8] = bytes(2)

    # Restart a fixed ten-tick quiet period on every accepted analog step.
    # Arm after gain/quantisation, using the signed delta actually applied to X.
    put(0x3a53, 0x3a56, "02 3d 00")
    assert base[0x3c21:0x3c27] == bytes.fromhex("e8 78 8b 26 f6 22")
    put(0x3c21, 0x3c24, "02 16 b1")
    put(0x16b1, 0x16d1, """
        e8 60 @axis
        30 e7 @positive
        74 20 80 @arm
        positive:
        74 10
        arm:
        12 3b cb 90 81 e1 74 0a f0 15 82 e4 f0
        axis:
        e8 78 8b 02 3c 24
    """)
    at = image.index(bytes.fromhex('60 04 e4 f0 80 27'), 0x1567, 0x15b9)
    image[at+2] = 0x14
    # Second journal staging slot occupies 81d8..81ec.
    for start,end in ((0x1567,0x15b9),(0x16b1,0x16db)):
        for old,new in ((0xe0,0xed),(0xe1,0xee)):
            pattern = bytes((0x90,0x81,old))
            image[start:end] = image[start:end].replace(pattern,bytes((0x90,0x81,new)))

    # GET vC9 keeps the monitor samples and release settings in place. Replace
    # the two constant Entry bytes with mode/B1; stream B2..TT left in the tail.
    put(0x1d66, 0x1d74, "02 16 ea")
    put(0x16ea, 0x170b, """
        90 81 ef e0 ff a3 e0 90 ff dc cf f0 ef f0
        74 c9 f0 02 1d 98
    """)
    put(0x1987, 0x199b, "7c f1 7e 0f 02 2e 90")
    put(0x2e90, 0x2eae, """
        copy:
        75 83 81 8c 82 e0 90 ff dc f0 0c de @copy
        d0 e0 f8 d0 e0 fc 02 38 a9
    """)
    return base, bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bin', type=Path)
    args = parser.parse_args()
    base, image = build()
    dest = BUILD / 'DAO_SS001_KEYBOARD_CONFIG_EXPERIMENT.hex'
    write_phase_hex(image, dest)
    records = load_hex(dest)
    assert image == bytes(records.get(i,255) for i in range(len(image)))
    assert all(image[address] == base[address] for address in range(END, len(image)))
    for label, data in [('base', base), ('keyboard', image)]:
        print(label, 'non-FF', sum(v != 255 for v in data[:END]), 'FF', data[:END].count(255))
    if args.bin:
        args.bin.write_bytes(image)
