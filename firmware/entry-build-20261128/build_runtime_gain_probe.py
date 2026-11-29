"""CPU-only dynamic integer-gain probe based on the REV9652 image."""

from pathlib import Path

from build_persistent_deadzone_probe import build_persistent_probe


GAIN_ADDRESS = 0x5C  # Synthetic test location; OEM ownership is not established.
FRACTION_ADDRESS = 0x5B  # Synthetic only; the OEM uses this byte.
XDATA_GAIN = 0x8030  # Candidate only; no exclusive ownership established.
XDATA_FRACTION = 0x8031


def fractional_gain_code(negative: bool, continuation: int) -> bytes:
    """Emit the isolated 0..20 tenths gain probe with signed carry."""
    code = bytearray((0xE5, GAIN_ADDRESS))
    if negative:
        code.extend((0xF4, 0x04))
    code.extend((0x25, FRACTION_ADDRESS, 0x30, 0xE7, 0x14))  # JNB ACC.7, positive
    code.extend((0xF4, 0x04, 0x75, 0xF0, 10, 0x84))  # magnitude / 10
    code.extend((0xC0, 0xE0, 0xE5, 0xF0, 0xF4, 0x04, 0xF5, FRACTION_ADDRESS))
    code.extend((0xD0, 0xE0, 0xF4, 0x04, 0x80, 0x08))
    code.extend((0x75, 0xF0, 10, 0x84, 0x85, 0xF0, FRACTION_ADDRESS, 0x00))
    code.extend((0x78, 0x8B, 0x26, 0xF6, 0x02, continuation >> 8, continuation & 255))
    return bytes(code)


def fractional_gain_xdata_code(negative: bool, continuation: int) -> bytes:
    """CPU probe using XDATA and preserving DPTR and bank-2 R6."""
    code = bytearray()
    labels = {}
    branches = []

    def emit(*values):
        code.extend(values)

    def branch(opcode, label, *operand):
        emit(opcode, *operand, 0)
        branches.append((len(code) - 1, label))

    def label(name):
        labels[name] = len(code)

    emit(0xC0, 0x82, 0xC0, 0x83, 0xC0, 0x16)  # DPTR and bank-2 R6
    emit(0x90, 0x80, 0x30, 0xE0)
    if negative:
        emit(0xF4, 0x04)
    emit(0xFE, 0xA3, 0xE0, 0x2E)  # R6=gain; add prior fraction
    branch(0x30, 'positive', 0xE7)
    emit(0xF4, 0x04, 0x75, 0xF0, 10, 0x84, 0xFE)  # magnitude / 10
    emit(0xE5, 0xF0, 0xF4, 0x04, 0xF0, 0xEE, 0xF4, 0x04)
    branch(0x80, 'apply')
    label('positive')
    emit(0x75, 0xF0, 10, 0x84, 0xFE, 0xE5, 0xF0, 0xF0, 0xEE)
    label('apply')
    emit(0x78, 0x8B, 0x26, 0xF6, 0xD0, 0x16, 0xD0, 0x83, 0xD0, 0x82)
    emit(0x02, continuation >> 8, continuation & 255)
    for offset, name in branches:
        distance = labels[name] - offset - 1
        if not -128 <= distance <= 127:
            raise ValueError('branch outside signed byte range')
        code[offset] = distance & 255
    return bytes(code)


def build_runtime_gain_probe(legacy_work: Path) -> bytes:
    image = bytearray(build_persistent_probe(legacy_work))
    for entry, target, continuation, negative in (
        (0x1A15, 0x3D00, 0x1A31, False),
        (0x1AB5, 0x3D20, 0x1AD1, True),
    ):
        if image[entry:entry + 4] != bytes.fromhex("74 00 ff 00"):
            raise ValueError("unexpected fixed analog axis dispatcher")
        code = bytearray((0x78, 0x8B, 0xE5, GAIN_ADDRESS))
        if negative:
            code.extend((0xF4, 0x04))  # Two's complement of gain.
        code.extend((0x26, 0xF6, 0x02, continuation >> 8, continuation & 255))
        if image[target:target + len(code)] != b"\xff" * len(code):
            raise ValueError("gain probe overlaps existing code")
        image[target:target + len(code)] = code
        image[entry:entry + 3] = bytes((0x02, target >> 8, target & 255))
    return bytes(image)


def build_fractional_gain_probe(legacy_work: Path) -> bytes:
    """Construct an offline-only fractional gain image, without host settings."""
    image = bytearray(build_persistent_probe(legacy_work))
    for entry, target, continuation, negative in (
        (0x1A15, 0x3D00, 0x1A31, False),
        (0x1AB5, 0x3D40, 0x1AD1, True),
    ):
        if image[entry:entry + 4] != bytes.fromhex("74 00 ff 00"):
            raise ValueError("unexpected fixed analog axis dispatcher")
        code = fractional_gain_xdata_code(negative, continuation)
        if image[target:target + len(code)] != b"\xff" * len(code):
            raise ValueError("fractional gain probe overlaps existing code")
        image[target:target + len(code)] = code
        image[entry:entry + 3] = bytes((0x02, target >> 8, target & 255))
    return bytes(image)
