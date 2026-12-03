"""Build the experimental INFINITAS/HID-Light image without multi-click."""
import argparse
from pathlib import Path

from infinitas_hid_light_probe import image as hid_light
from select_multiclick_space_probe import image as select_disabled, base as select_original
from build_phase_probe import write_phase_hex
from verify_oem_integration import load_hex


def build():
    image = bytearray(hid_light)
    for start, end in ((0x16a2, 0x170b), (0x287b, 0x2881)):
        assert image[start:end] == select_original[start:end]
        image[start:end] = select_disabled[start:end]
    return bytes(image)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    image = build()
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(i, 255) for i in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
    print("Experimental image non-FF bytes:", sum(value != 255 for value in image[:0x3f40]))
