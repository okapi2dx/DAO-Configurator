"""CPU-only candidate for persistent dynamic gain and REV9652 deadzone."""

from pathlib import Path

from build_runtime_gain_probe import build_fractional_gain_probe


def build_persistent_gain_probe(work: Path) -> bytes:
    image = bytearray(build_fractional_gain_probe(work))
    commit = image.index(bytes.fromhex('90 82 1b e0 02 3c 00'), 0x3800, 0x3ef0)
    boot_end = image.index(bytes.fromhex('d0 d0 d0 e0 d0 a8 02 35 6f'), 0x3c60, 0x3d00) + 6
    reply = bytes.fromhex('e5 5d f0 7e 3b e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    reply_start = image.index(reply, 0x3800, 0x3900)
    replacement = bytes.fromhex('e5 5d f0 90 80 30 e0 90 ff dc f0 7e 3a e4 f0 de fd 75 46 00 75 47 00 75 f9 40 d0 a8 02 36 c6')
    reply_end = image.index(bytes.fromhex('e5 4b 64 09 60 03 02 38 c7'), reply_start)
    if len(replacement) > reply_end - reply_start:
        raise ValueError('gain readback exceeds USB response block')
    image[reply_start:reply_end] = replacement.ljust(reply_end - reply_start, b'\xff')

    def assemble(origin, build):
        code, labels, branches = bytearray(), {}, []
        def emit(hexbytes): code.extend(bytes.fromhex(hexbytes))
        def label(name): labels[name] = len(code)
        def branch(op, name):
            emit(op); branches.append((len(code), name)); code.append(0)
        def jump(address): emit(f'02 {address >> 8:02x} {address & 255:02x}')
        build(emit, label, branch, jump)
        for offset, name in branches:
            distance = labels[name] - offset - 1
            if not -128 <= distance <= 127: raise ValueError('branch out of range')
            code[offset] = distance & 255
        if image[origin:origin + len(code)] != b'\xff' * len(code):
            raise ValueError(f'code overlap at {origin:04x}')
        image[origin:origin + len(code)] = code

    def save(e, label, branch, jump):
        e('90 82 14 e0 b4 47 03'); jump(0x3E10)
        e('90 82 1b e0'); jump(0x3C00)
    assemble(0x3DF0, save)

    def gain_save(e, label, branch, jump):
        e('90 82 1f e0'); branch('70', 'fail')  # high gain byte must be zero
        e('90 82 1e e0 b4 15 00'); branch('50', 'fail')
        e('44 80 a2 d0 b3 92 e6 fe fd 78 01 12 3a e3')
        branch('50', 'fail')
        e('78 01 12 3a c6'); branch('50', 'fail')
        e('6e'); branch('70', 'fail')
        e('ee 54 3f 90 80 30 f0 a3 e4 f0')
        jump(commit + 7)
        label('fail'); jump(0x3A82)
    assemble(0x3E10, gain_save)

    def boot(e, label, branch, jump):
        e('c0 a8 c2 af c0 e0 c0 d0 75 d0 00 c0 00 c0 02 c0 03 c0 04 c0 05 c0 07 c0 82 c0 83 c0 94')
        e('90 80 30 74 14 f0 a3 e4 f0')  # 2.0x and zero fraction
        e('e5 af 64 80'); branch('70', 'done')
        e('78 01 12 3a c6'); branch('50', 'done')
        branch('30 e7', 'done'); branch('30 d0', 'done')
        e('54 3f b4 15 00'); branch('50', 'done')
        e('90 80 30 f0')
        label('done')
        e('d0 94 d0 83 d0 82 d0 07 d0 05 d0 04 d0 03 d0 02 d0 00 d0 d0 d0 e0 d0 a8')
        jump(0x356F)
    assemble(0x3E80, boot)
    image[commit:commit + 4] = bytes.fromhex('02 3d f0 00')
    image[boot_end:boot_end + 3] = bytes.fromhex('02 3e 80')
    image[0x433:0x435] = b'\x53\x96'
    return bytes(image)
