"""Compact the analog gain path without changing boot or USB setup."""

from pathlib import Path

from build_boot_preserved_settings_probe import build_boot_preserved_settings_probe
from build_quadrature_probe import assemble

GAIN_START = 0x3D00
GAIN_END = 0x3D7A


def build_compact_gain_probe(work: Path) -> bytes:
    baseline = build_boot_preserved_settings_probe(work)
    image = bytearray(baseline)
    # The gate supplies +/-1 in bank-2 R7. Its caller already saves R6, R0
    # and DPTR and restores them before resuming the original main loop.
    shared = assemble(GAIN_START, """
        ef a2 e7          ; Carry selects negative gain for a negative step.
        90 80 30 e0
        50 @gain_ready
        f4 04
    gain_ready:
        fe a3 e0 2e
        30 e7 @positive
        f4 04 75 f0 0a 84 fe
        e5 f0 f4 04 f0 ee f4 04
        80 @publish
    positive:
        75 f0 0a 84 fe e5 f0 f0 ee
    publish:
        78 8b 26 f6 22
    """)
    reset_phase = bytes.fromhex('90 80 32 74 ff f0 22')
    phase_address = GAIN_START + len(shared)
    body = shared + reset_phase
    if len(body) > GAIN_END - GAIN_START:
        raise ValueError('shared gain code exceeds existing region')

    # The only call sites are the signed analog dispatcher and, separately,
    # the USB success epilogue's phase reset. Digital mode bypasses gain.
    if (baseline[0x3A53:0x3A5D] != bytes.fromhex('ef 20 e7 03 02 3d 00 02 3d 40')
            or baseline[0x3BF6:0x3BF9] != bytes.fromhex('12 3d 38')
            or baseline[0x3D38:0x3D3F] != reset_phase):
        raise ValueError('gain dispatch or phase reset moved')
    image[0x3A53:0x3A5D] = bytes.fromhex('02 3d 00') + b'\xff' * 7
    image[0x3BF6:0x3BF9] = b'\x12' + phase_address.to_bytes(2, 'big')
    image[GAIN_START:GAIN_END] = body.ljust(GAIN_END - GAIN_START, b'\xff')
    return bytes(image)

