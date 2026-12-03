"""Experimental split-edge lockout debounce using the existing 1 ms scan."""
import argparse
from pathlib import Path

from build_hid_light_no_select_multiclick import build as build_base
from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from verify_oem_integration import load_hex


def build(*, entry_usb=False):
    image = bytearray(build_base())
    if entry_usb:
        # Keep the split settings journal and INFINITAS lock, but use the
        # original five-byte Entry input and its matching HID descriptor.
        from infinitas_mode_space_probe import image as entry
        for start, end in ((0x46b, 0x46d), (0x5a1, 0x707), (0x18c8, 0x18d3),
                           (0x1551, 0x155a), (0x326a, 0x3270)):
            image[start:end] = entry[start:end]
    original = bytes(image[0x3d6c:0x3dab])
    assert original[:7] == bytes.fromhex("ff 90 81 60 e0 fc 7d")
    # One countdown per button is reloaded on acceptance. The accepted
    # state selects the press or release lockout. A zero window accepts
    # the next change immediately on the following scan.
    code = assemble(0x3d6c, """
        ff 90 81 60 e0 fc
        7d 01 7e 07 78 64 79 6b
        key:
        89 82 e0 60 @check
        14 f0 70 @next
        check:
        ef 6c 5d 60 @next
        ec 6d fc
        88 82
        ef 5d 70 @threshold
        e8 24 4e f5 82
        threshold:
        e0 89 82 f0
        next:
        08 09 ed 23 fd de @key
        90 81 60 ec f0 ef 54 80 4c 22
    """)
    assert len(code) == len(original)
    image[0x3d6c:0x3dab] = code
    return bytes(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--entry-usb", action="store_true")
    args = parser.parse_args()
    image = build(entry_usb=args.entry_usb)
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(i, 255) for i in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
    print("Non-FF application bytes:", sum(value != 255 for value in image[:0x3f40]))
