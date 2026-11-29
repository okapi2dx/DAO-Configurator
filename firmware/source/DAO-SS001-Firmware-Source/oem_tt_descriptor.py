"""Relocate the normal-mode gamepad Feature descriptor in an offline ROM."""

import shutil
import subprocess
import tempfile
from pathlib import Path

from audit_oem_ep0_routes import EMULATOR
from audit_oem_feature_compat import read_contiguous, preview_unnumbered_feature
from build_offline_overlay import OVERLAY_START
from rom_gate import APP_END, ROOT, STOCK, audit as rom_audit, parse_hex

STOCK_REPORT_ADDRESS = 0x056F
CONFIG_HID_LENGTH = 0x046B
REPORT_ROUTE = 0x1974
STOCK_ROUTE = bytes.fromhex("7546007547327556ff75570575586f8019")


def patch_descriptor(rom, destination):
    """Return changed bytes after checking the normal-mode ROM and placement."""
    if read_contiguous(rom, REPORT_ROUTE, len(STOCK_ROUTE)) != STOCK_ROUTE:
        raise ValueError("unexpected normal-mode report descriptor route")
    if read_contiguous(rom, CONFIG_HID_LENGTH, 2) != b"\x32\x00":
        raise ValueError("unexpected gamepad HID descriptor length")
    original = read_contiguous(rom, STOCK_REPORT_ADDRESS, 50)
    preview = preview_unnumbered_feature(original)
    descriptor = bytes.fromhex(preview["candidate_descriptor_hex"])
    end = destination + len(descriptor)
    if not OVERLAY_START <= destination < end <= APP_END:
        raise ValueError("Feature descriptor outside application extension window")
    if any(address in rom for address in range(destination, end)):
        raise ValueError("Feature descriptor overlaps linked ROM")
    # The existing GET_DESCRIPTOR handler carries the source and remaining
    # length through both EP0 IN packets. Keep all send instructions intact.
    return {
        CONFIG_HID_LENGTH: len(descriptor),
        REPORT_ROUTE + 5: len(descriptor),
        REPORT_ROUTE + 11: destination >> 8,
        REPORT_ROUTE + 14: destination & 0xFF,
        **dict(enumerate(descriptor, destination)),
    }


def verify_descriptor_transfer(rom):
    image = bytearray([0xFF]) * 65536
    for address, value in rom.items():
        image[address] = value
    compiler = shutil.which("gcc")
    if compiler is None:
        raise FileNotFoundError("GCC required for descriptor emulator")
    with tempfile.TemporaryDirectory(prefix="ss001-feature-descriptor-") as tmp:
        folder = Path(tmp)
        binary = folder / "descriptor.bin"
        runner = folder / "descriptor.exe"
        binary.write_bytes(image)
        subprocess.run(
            [compiler, "-O2", "-I" + str(EMULATOR[0].parent),
             str(ROOT / "probe_oem_tt_descriptor.c"),
             *(str(path) for path in EMULATOR), "-o", str(runner)],
            check=True, capture_output=True, text=True, timeout=45,
        )
        subprocess.run([str(runner), str(binary)], check=True, timeout=45)


def audit():
    if not rom_audit(STOCK)["stock_identical"]:
        raise ValueError("unexpected stock ROM")
    rom = parse_hex(STOCK)
    patch = patch_descriptor(rom, OVERLAY_START)
    verify_descriptor_transfer(rom | patch)
    return {
        "gamepad_report_descriptor_bytes": patch[CONFIG_HID_LENGTH],
        "new_rom_bytes": len(patch.keys() - rom.keys()),
        "changed_stock_bytes": sum(address in rom and rom[address] != value
                                   for address, value in patch.items()),
        "ep0_descriptor_transfer_verified_in_emulator": True,
    }


if __name__ == "__main__":
    print(audit())
