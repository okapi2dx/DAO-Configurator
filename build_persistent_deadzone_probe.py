"""Build the REV9652 diagnostic with one EEPROM byte for the pulse threshold."""

from pathlib import Path

from build_runtime_deadzone_probe import THRESHOLD, build_probe


def build_persistent_probe(legacy_work: Path) -> bytes:
    image = bytearray(build_probe(legacy_work))
    # REV9645 primitives take R0 as an offset in the slot at 0x3F80.
    # Read returns A, write takes R5, and carry reports I2C success.
    read, write = 0x3AC6, 0x3AE3
    if (image[read:read + 5] != bytes.fromhex("12 3a ac 50 13")
            or image[write:write + 5] != bytes.fromhex("12 3a ac 50 20")
            or image[0x3ABD:0x3AC0] != bytes.fromhex("e8 44 80")):
        raise ValueError("unexpected EEPROM routine layout")

    def instruction(address):
        return b"\x12" + address.to_bytes(2, "big")  # LCALL

    commit_prefix = bytes.fromhex("90 82 1b e0 12")
    commit = image.index(commit_prefix, 0x3800, 0x3EF0)
    if image.count(commit_prefix, 0x3800, 0x3EF0) != 1:
        raise ValueError("unexpected USB commit layout")
    update = int.from_bytes(image[commit + 5:commit + 7], "big")

    save, boot = 0x3C00, 0x3C60
    # Store an odd-parity byte with bit 7 set and a six-bit value. The marked
    # record excludes erased 0xFF, and detects any single-bit change.
    encode = bytes.fromhex("44 80 a2 d0 b3 92 e6")  # ORL A,#80; C=!P; A.6=C
    save_code = bytearray(encode)
    save_code.extend(bytes.fromhex("fe fd 78 00"))  # Preserve encoded value in R6.
    save_code.extend(instruction(write))
    save_code.extend(bytes.fromhex("40 03 02 3a 82 78 00"))
    save_code.extend(instruction(read))
    save_code.extend(bytes.fromhex("40 03 02 3a 82 6e 60 03 02 3a 82"))
    save_code.extend(bytes.fromhex("ee 54 3f"))
    save_code.extend(instruction(update))
    # The USB hook jumps into the save block, so both paths keep its stack.
    save_code.extend(b"\x02" + (commit + 7).to_bytes(2, "big"))

    # Run after the code-bank transition and before OEM mode dispatch. The
    # older diagnostic hook at 0x238E could be skipped for other OEM modes.
    prologue = bytes.fromhex("c0 a8 c2 af c0 e0 c0 d0 75 d0 00 c0 00 c0 02 c0 03 c0 04 c0 05 c0 07 c0 94")
    restore = bytes.fromhex("d0 94 d0 07 d0 05 d0 04 d0 03 d0 02 d0 00 d0 d0 d0 e0 d0 a8 02 35 6f")
    read_value = bytes((0x75, THRESHOLD, 0))
    read_value += bytes.fromhex("e5 af 64 80 70 16 78 00") + instruction(read)
    # Skip the store on I2C failure, a missing marker, even parity, or >50.
    read_value += bytes.fromhex("50 0f 30 e7 0c 30 d0 09 54 3f b4 33 00 50 02")
    read_value += bytes((0xF5, THRESHOLD))
    boot_code = prologue + read_value + restore

    for address, code in ((save, save_code), (boot, boot_code)):
        if image[address:address + len(code)] != b"\xff" * len(code):
            raise ValueError(f"persistent routine overlaps at 0x{address:04X}")
        image[address:address + len(code)] = code
    if image[0x2381:0x2384] != bytes.fromhex("12 35 6f"):
        raise ValueError("unexpected OEM boot hook")
    image[commit + 4:commit + 7] = b"\x02" + save.to_bytes(2, "big")
    image[0x2381:0x2384] = instruction(boot)
    image[0x433:0x435] = b"\x52\x96"
    return bytes(image)
