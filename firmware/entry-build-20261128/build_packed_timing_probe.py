"""Pack the ten timing settings into one XDATA block for future EEPROM I/O."""

from pathlib import Path

from build_timing_readback_probe import build_timing_readback_probe


def build_packed_timing_probe(work: Path) -> bytes:
    image = bytearray(build_timing_readback_probe(work))

    def patch(address, old, new):
        old, new = bytes.fromhex(old), bytes.fromhex(new)
        if len(old) != len(new) or image[address:address + len(old)] != old:
            raise ValueError(f'unexpected code at {address:04x}')
        image[address:address + len(new)] = new

    # 8061..806A hold exactly the same payload order as USB and EEPROM:
    # gain LE, hold, B1..B7. The filter state and active hold are separate.
    patch(0x3D03, '90 80 53', '90 80 61')
    gain = bytes(image[0x3D00:0x3D38])
    old = bytes.fromhex('a3 e0 2e fe a3 e0 3f ff')
    if gain.count(old) != 1 or not gain.endswith(b'\xff' * 2):
        raise ValueError('gain remainder split moved')
    patch(0x3D00, gain.hex(), gain[:-2].replace(old, bytes.fromhex('75 82 72 e0 2e fe a3 e0 3f ff')).hex())
    patch(0x3E3D, '90 80 55', '90 80 72')

    # 806B..8071 per-button counters, 8072..8073 signed fraction, 8074 hold.
    address = image.index(bytes.fromhex('78 61 79 68'), 0x3D6C, 0x3DAB)
    patch(address, '78 61 79 68', '78 64 79 6b')
    patch(0x3BCB, 'f5 f0 90 80 50 e0 70 01 04 a3 f0 90 80 37 e5 f0 f0 22 ff ff',
                  'f5 f0 90 80 63 e0 70 01 04 75 82 74 f0 90 80 37 e5 f0 f0 22')
    patch(0x3DD2, '90 80 51', '90 80 74')

    # One linear USB copy replaces the three small copies. Reclaim their
    # dispatch helper's entire pocket for the next settings-writing path.
    patch(0x38A0, '12 39 06 7e 2d', '12 39 7c 7e 2d')
    helper = bytes.fromhex('7c 53 7e 02 12 39 7c 7c 50 7e 01 12 39 7c 7c 61 7e 07 12 39 7c 22')
    patch(0x3906, helper.hex(), (b'\xff' * len(helper)).hex())
    copy = bytes.fromhex('75 83 80 8c 82 e0 90 ff dc f0 0c de f3 22')
    patch(0x397C, (copy + b'\xff' * 4).hex(), (bytes.fromhex('7c 61 7e 0a') + copy).hex())
    return bytes(image)

