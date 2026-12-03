"""REV9669 candidate: persistent Default/Entry USB identity selection."""
from pathlib import Path

from build_phase_probe import write_phase_hex
from build_quadrature_probe import assemble
from build_rom_usb_compact_9668 import build_rom_usb_compact_9668
from verify_oem_integration import load_hex


def build_controller_mode(work, *, auto_reconnect=False, compact=False, extra_dense=None,
                          reuse_short_descriptor=False):
    use_extra_dense = compact if extra_dense is None else extra_dense
    base, regions = build_rom_usb_compact_9668(
        work, with_regions=True, dense=True, extra_dense=use_extra_dense)
    image = bytearray(base)
    cursor = [start for start, _ in regions]

    def put(region, source):
        start = cursor[region]
        code = assemble(start, source) if isinstance(source, str) else source
        end = start + len(code)
        assert end <= regions[region][1], (hex(start), len(code))
        assert image[start:end] == b'\xff' * len(code)
        image[start:end] = code
        cursor[region] = end
        return start

    def patch(address, old, new):
        old = bytes.fromhex(old)
        assert image[address:address+len(old)] == old
        assert len(old) == len(new)
        image[address:address+len(new)] = new

    def jump(address):
        return b'\x02' + address.to_bytes(2, 'big')

    def call(address):
        return b'\x12' + address.to_bytes(2, 'big')

    # Reuse the existing parity-protected digital flag byte. Bit 0 remains
    # digital, bit 1 is the saved controller mode. Old 0/1 records migrate
    # to Default without another EEPROM transaction or an enlarged journal.
    # Boot-only journal buffer 8190/8191 holds saved/active mode after restore.
    boot = put(0, """
        12 3c 14
        90 81 8f e0 fe 54 01 f0
        ee 03 54 01 a3 f0 a3 f0 22
    """)
    patch(0x3ea2, '12 3c 14', call(boot))
    bounds = put(0, """
        b8 03 @read
        7c 04
    read:
        02 3a 5d
    """)
    patch(0x2995, '12 3a 5d', call(bounds))

    encode = put(0, """
        b9 03 @encode
        fe 90 81 90 e0 23 4e
    encode:
        44 80 a2 d0 b3 92 e6 02 3b b2
    """)
    patch(0x3bab, '44 80 a2', jump(encode))

    # Mode SET is the existing CRC-checked S6C1 protocol with tag M,
    # field zero and value zero or one. Keep the active identity stable
    # until the next controller startup, including during the SET handshake.
    setter = put(0, ("""
        b4 4d @other
        90 82 15 e0 70 @fail
        90 82 1e e0 ff a3 e0 70 @fail
        ef 54 fe 70 @fail
        90 81 90 e0 6f 60 @success
    """ if compact else """
        b4 4d @other
        90 82 15 e0 70 @fail
        90 82 1f e0 70 @fail
        90 82 1e e0 b4 02 00 50 @fail
        ff 90 81 90 e0 6f 60 @success
    """) + """
        ef 23 fe 90 81 8f e0 4e
        44 80 a2 d0 b3 92 e6 79 03 12 39 e2 50 @fail
        e5 f0 03 54 01 90 81 90 f0
    success:
        02 3a 00
    fail:
        02 3a 82
    other:
        02 3d f4
    """)
    # Route the CRC-validated non-timing tag through a local jump island.
    bridge = 0x391c
    patch(bridge, 'ff ff ff', jump(setter))
    patch(0x390f, 'a1 f4', bytes([0x21, 0x1c]))

    descriptor = bytearray(base[0x427:0x439])
    descriptor[8:12] = bytes.fromhex('cf 1c 18 10')
    revision = '6a 96' if auto_reconnect else '69 96'
    descriptor[12:14] = bytes.fromhex(revision)
    if reuse_short_descriptor:
        # The OEM short device-descriptor request reads only the first two
        # bytes from 0x0494. Reuse its otherwise unused tail for Entry mode.
        assert descriptor[:8] == base[0x494:0x49c]
        image[0x49c:0x4a6] = descriptor[8:]
        entry = 0x494
    else:
        entry = put(1, bytes(descriptor))
    patch(0x42f, 'cf 1c 48 80 68 96', bytes.fromhex('ed fe 00 00 ' + revision))
    if reuse_short_descriptor:
        # Both descriptor addresses are in page 0x04. Let the existing
        # 0x18F5 path use a shared high byte, then select only the low byte.
        # Moving MOV R7,#0x12 before CJNE saves three bytes in the selector.
        # CJNE moves three bytes later, so shorten its relative branch by 3.
        patch(0x17cc, '78 86 e6 b4 02 09 75 47 12',
              bytes.fromhex('75 47 12 78 86 e6 b4 02 06'))
        select = put(1, f"""
            75 58 27
            90 81 91 e0 60 @ready
            75 58 94
        ready:
            01 {'f4' if use_extra_dense else 'f5'}
        """)
    else:
        select = put(1, (f"""
            75 57 04 75 58 27
            90 81 91 e0 60 @ready
            75 57 {entry >> 8:02x} 75 58 {entry & 255:02x}
        ready:
            75 47 12 02 18 e8
        """ if compact else f"""
            90 81 91 e0 60 @default
            75 57 {entry >> 8:02x} 75 58 {entry & 255:02x} 80 @ready
        default:
            75 57 04 75 58 27
        ready:
            75 47 12 02 18 e8
        """))
    descriptor_tail = 'f4' if use_extra_dense else 'f5'
    patch(0x17db, '75 47 12 75 58 27 02 18 ' + descriptor_tail, jump(select) + b'\xff'*6)

    # Append saved and active mode to the formerly zero-padded DZP1 report.
    # R6 is overwritten by the padding count; use R7 to exchange the two
    # bytes and retain the original final R7 value (active mode).
    readback = put(1, ("""
        90 81 90 e0 ff a3 e0
        90 ff dc cf f0 ef f0
        7e 2b e4 02 38 a6
    """ if compact else """
        90 81 90 e0 fe a3 e0 ff
        90 ff dc ee f0 ef f0
        7e 2b e4 02 38 a6
    """))
    # The original loop writes A to the endpoint FIFO and DJNZ returns
    # to the same MOVX. Emit two extra bytes and reduce zero padding by two.
    patch(0x38a3, '7e 2d e4', jump(readback))

    if auto_reconnect:
        # Stock 1542 is the main-loop button/mode handler. Its OEM mode
        # change calls 34AB, which clears D9.6, waits twice, initializes
        # USB again and resets the USB software state at 3110. Reuse that
        # routine from the same main-loop context, after SET has returned.
        # Give the old EP0 status stage a short grace period. USB detach
        # and active mode publication are atomic against USB interrupts.
        if compact:
            # Share the mode comparison; keep both checks around the delay.
            compare = put(0, "90 81 90 e0 fe a3 e0 6e 22")
            assert (cursor[1] + 2) >> 11 == compare >> 11
            assert (cursor[1] + 13) >> 11 == compare >> 11
            acall = f"{0x11 | ((compare >> 3) & 0xe0):02x} {compare & 255:02x}"
            reconnect = put(1, f"""
                {acall} 60 @done
                7f 00 7e 10 12 33 c2
                {acall} 60 @done
                c2 af 53 d9 bf ee f0 d2 af
                12 34 ab
            done:
                02 15 42
            """)
        else:
            grace = put(0, "7f 00 7e 10 02 33 c2")
            reconnect = put(1, f"""
                90 81 90 e0 fe a3 e0 6e 60 @done
                12 {grace >> 8:02x} {grace & 255:02x}
                90 81 90 e0 fe a3 e0 6e 60 @done
                c2 af 53 d9 bf ee f0 d2 af
                12 34 ab
            done:
                02 15 42
            """)
        patch(0x23f3, '12 15 42', call(reconnect))
        patch(0x241c, '12 15 42', call(reconnect))
        assert image[0x34ab:0x34ca] == base[0x34ab:0x34ca]

    assert image[0x3f40:] == base[0x3f40:]
    return bytes(image)


if __name__ == '__main__':
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--compact', action='store_true')
    parser.add_argument('--auto-reconnect', action='store_true', help='Build REV966A using the OEM USB reinitialization path')
    parser.add_argument('--no-extra-dense', action='store_true', help='Keep compact controller routines while using the smaller dense USB layout')
    parser.add_argument('--reuse-short-descriptor', action='store_true', help='Reuse the OEM two-byte device-descriptor slot for Entry mode')
    args = parser.parse_args()
    image = build_controller_mode(
        args.legacy_work.resolve(), auto_reconnect=args.auto_reconnect,
        compact=args.compact, extra_dense=False if args.no_extra_dense else None,
        reuse_short_descriptor=args.reuse_short_descriptor)
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(i, 255) for i in range(0x4000)) == image[:0x4000]
    assert not any(i >= 0x4000 for i in exported)
