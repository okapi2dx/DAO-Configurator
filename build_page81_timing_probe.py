"""Move new settings away from the USB transmit staging mirror."""

from pathlib import Path

from build_shared_eeprom_writer import build_shared_eeprom_writer


def build_page81_timing_probe(work: Path) -> bytes:
    image = bytearray(build_shared_eeprom_writer(work))

    def move(start, end, source, target, count=1):
        source, target = bytes.fromhex(source), bytes.fromhex(target)
        segment = bytes(image[start:end])
        if len(source) != len(target) or segment.count(source) != count:
            raise ValueError(f'XDATA access moved at {start:04x}')
        image[start:end] = segment.replace(source, target)

    # REV9664 returns the feature header from 8080 onward, which confirms
    # that the USB FIFO occupies that range. Earlier hardware tests retained
    # values through 8110..8253; take a subrange disjoint from the SET FIFO.
    # Changing page is an emulator candidate until reverified on this build.
    move(0x3D00, 0x3D38, '90 80 61', '90 81 61')
    move(0x3E37, 0x3E49, '90 80 72', '90 81 72')
    move(0x3D6C, 0x3DAB, '90 80 60', '90 81 60', count=2)
    move(0x3E27, 0x3E37, '90 80 60', '90 81 60')
    move(0x3BCB, 0x3BDF, '90 80 63', '90 81 63')
    move(0x3DD2, 0x3DE7, '90 80 74', '90 81 74')
    move(0x397C, 0x3991, '75 83 80', '75 83 81')
    move(0x3DC7, 0x3DD2, '75 83 80', '75 83 81')
    move(0x3F2F, 0x3F39, '90 80 61', '90 81 61')
    move(0x3BDF, 0x3BE8, '90 80 72', '90 81 72')
    return bytes(image)

