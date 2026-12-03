"""SS001 Entry keyboard configuration plus shared 0..50 tick turntable delay."""
from build_keyboard_integrated import build as keyboard_build, BUILD, END, assemble, load_hex, write_phase_hex


def build():
    _, base = keyboard_build()
    image = bytearray(base)

    def put(start, end, source):
        code = assemble(start, source)
        assert len(code) <= end-start, (hex(start), len(code), end-start)
        image[start:end] = code.ljust(end-start, b'\xff')

    # Fixed Entry never selects the old mode-2 49-byte report. Keep the
    # alternate USB path at 3265 and bypass only the retired mode switch.
    assert base[0x325c:0x3265] == bytes.fromhex('78 86 e6 b4 02 08 12 22 7f')
    put(0x325c, 0x3265, '80 0c')
    image[0x227f:0x2375] = b'\xff'*246

    # Advertise the 11-byte keyboard array using the usual one-byte ReportCount
    # item. Give Windows a new device revision for the revised HID descriptor.
    keyboard = bytes.fromhex("""
        05 01 09 06 a1 01 05 08 19 01 29 05 15 00 25 01
        75 01 95 05 91 02 75 03 95 01 91 01
        05 07 19 00 29 e7 15 00 26 e7 00 75 08 95 0b 81 00 c0
    """)
    image[0x501:0x540] = keyboard.ljust(63, b'\xff')
    for address in (0x48b, 0x4f8, 0x18da):
        assert image[address] == 63
        image[address] = len(keyboard)
    for address in (0x433, 0x4a0):
        assert image[address:address+2] == bytes.fromhex('6a 96')
        image[address] = 0x6c

    # The preceding startup loop clears the timing fields. Set only the
    # default gain to 1000, then continue into the saved-settings restore.
    assert image[0x3e52:0x3e66] == bytes.fromhex(
        '90 80 30 e0 75 f0 64 a4 90 81 61 f0 a3 e5 f0 f0 a3 74 0f f0')
    put(0x3e52, 0x3e66, '90 81 61 74 e8 f0 a3 74 03 f0 02 3e 66')

    # In gamepad mode, leave EP83 idle. Send a single release report when
    # returning from keyboard mode so that no keyboard keys remain pressed.
    put(0x2e58, 0x2e90, """
        30 3a @done
        e5 f4 20 e0 @done
        20 32 @done
        75 db 13 e4 f5 dd
        90 81 ef e0 70 @keys
        75 82 9e e0 60 @done
        e4 f0
        90 ff dc 7e 0b
        clear:
        f0 de @clear
        send:
        75 fc 0b 43 f4 01
        done:
        22
        keys:
        75 82 9e f0
        12 21 92 80 @send
    """)

    # Preserve settings slot numbers for older EEPROM records. Send only
    # slots B1..B7, B9/START, B10/SELECT, and the two direction latches.
    keys = """
        90 81 60 e0 ff 79 f0 7e 07 12 {write_slots}
        78 93 e6 ff 79 f8 7e 02 12 {write_slots}
        12 23 50 c4 ff 79 fe 7e 02
    """
    writer = 0x2192 + len(assemble(0x2192, keys.format(write_slots='00 00')))
    put(0x2192,0x21ca,keys.format(write_slots=writer.to_bytes(2,'big').hex(' ')) + """
        slot:
        ef c3 13 ff e4 50 @write
        75 83 81 89 82 e0
        write:
        90 ff dc f0 09 de @slot
        22
    """)

    # Field 17 follows the existing key record. Both restore and SET use
    # this unsigned upper-bound check. Erased values, including keys, default to zero.
    put(0x227f, 0x2295, """
        b9 c0 @other
        b4 02 00 22
        other:
        b9 d1 @key
        b4 33 00 22
        key:
        b4 e8 00 22
    """)
    put(0x21e0, 0x2220, """
        79 c0
        next:
        e9 f8 12 3a c6 50 @default
        12 22 7f 40 @store
        default:
        e4
        store:
        f5 f0 12 23 20 f5 82 75 83 81 e5 f0 f0
        09 b9 d2 @next
        90 81 9e e4 f0
        12 22 95 02 16 d1
    """)
    image[0x2268:0x227a] = b'\xff'*18
    image[image.index(bytes.fromhex('b4 d1 00'),0x21ca,0x21e0)+1]=0xd2
    put(0x2220, 0x2268, """
        90 82 14 e0 b4 4b @legacy
        a3 e0 b4 12 00 50 @bad
        24 c0 f9 90 82 1f e0 70 @bad
        15 82 e0 12 22 7f 50 @bad
        12 39 e2 50 @bad
        12 23 20 f5 82 75 83 81 e5 f0 f0
        b9 c0 @delay
        12 3a 24
        delay:
        b9 d1 @ok
        12 22 95
        ok:
        02 3a 00
        bad:
        02 3a 82
        legacy:
        02 39 0a
    """)
    # 819C delay, 819D direction, 8101..812F and 8138..813A history.
    # The original ring returned three zero samples per revolution at 50 ms
    # on real hardware. Skip 8130..8137 and keep the cursor/output after it.
    # Keep the live delay away from 8100, which did not retain the setting
    # between feature reads on hardware. USB OUT DMA can also clear 8037.
    # The departing sample is read before overwrite, so 50 slots suffice.
    put(0x2295, 0x22d0, """
        c0 a8 c2 af c0 e0 c0 82 c0 83 c0 d0 e8 c0 e0
        12 21 87 70 @neutral
        78 8b e6 80 @fill
        neutral:
        e4
        fill:
        90 81 01 78 2f
        loop:
        f0 a3 d8 @loop
        75 82 38 78 03
        tail:
        f0 a3 d8 @tail
        a3 f0 15 82 e4 f0
        02 23 30
    """)
    put(0x2268,0x227a, """
        e0 04 b4 30 00 40 @mapped
        24 08
        mapped:
        f5 82 22
    """)
    # Post-tick snapshot runs once per existing timer event, after hold.
    assert base[0x23de:0x23e1] == bytes.fromhex('12 3b e8')
    put(0x23de, 0x23e1,'12 22 d0')
    put(0x22d0, 0x2320, """
        12 3b e8 c0 a8 c2 af c0 e0 c0 82 c0 83 c0 d0 e8 c0 e0
        90 81 9c e0 60 @done
        12 21 87 60 @axis
        90 81 9d e0 80 @store
        axis:
        78 8b e6
        store:
        c0 e0 90 81 3b 12 22 68 e0 f8 d0 e0 f0
        90 81 3c e8 f0 15 82 e0 04 f8
        75 82 9c e0 68 70 @advance
        78 00
        advance:
        75 82 3b e8 f0
        done:
        02 23 30
    """)
    put(0x2320,0x2330,'e9 24 2f b9 d1 @store\n74 9c\nstore:\n22')
    put(0x2330,0x2340,'d0 e0 f8 d0 d0 d0 83 d0 82 d0 e0 d0 a8 22')
    # At zero delay, report builders read the live value even between ticks.
    put(0x2340,0x2350, '90 81 9c e0 60 @live\n75 82 3c e0 22\nlive:\n78 8b e6 22')
    put(0x2350,0x2360, '90 81 9c e0 60 @live\n75 82 3c e0 22\nlive:\n75 82 9d e0 22')
    put(0x3cc1,0x3cc4,'12 23 40')
    at=image.index(bytes.fromhex('90 80 37 e0'),0x3cd2,0x3cda)
    put(at,at+4,'12 23 50 00')
    # With no direction latched, the analog timer must leave X alone.
    # The previous single comparison treated a cleared latch as reverse.
    assert image[0x1567:0x156d] == bytes.fromhex('12 21 87 00 70 43')
    put(0x1567, 0x15b9, """
        12 21 87 70 @digital
        c0 a8 c2 af c0 d0 e8 c0 e0
        90 81 63 e0 60 @exit
        90 81 ee e0 60 @holding
        14 f0 80 @exit
        holding:
        90 81 74 e0 60 @exit
        14 f0
        90 81 ed e0 04 c3 94 0a 40 @fraction
        f0
        90 81 9d e0 78 8b
        b4 10 @reverse
        06 80 @exit
        reverse:
        b4 20 @exit
        16 80 @exit
        fraction:
        24 0a f0
        exit:
        02 16 dc
        digital:
        90 81 74 02 3d d5
    """)
    # Stop the old hold when the shared input reset clears its direction.
    # Mode switches also reinitialise the same delay history.
    put(0x3a35,0x3a39,'12 23 68 00')
    put(0x3c9e,0x3ca3,'12 23 68 00 00')
    put(0x2368,0x2375,'90 81 74 e4 f0 75 82 9d f0 02 22 95')
    for address in (0x3bd8,0x3ddc):
        assert image[address:address+3] == bytes.fromhex('90 80 37')
        put(address,address+3,'90 81 9d')
    put(0x16ea,0x170b, """
        90 81 ef e0 ff a3 e0 90 ff dc cf f0 ef f0
        90 81 9c e0 44 80 90 ff dc f0 02 1d 98
    """)
    return base,bytes(image)


if __name__=='__main__':
    base,image=build()
    path=BUILD/'DAO_SS001_KEYBOARD11_EXPERIMENT.hex'
    write_phase_hex(image,path)
    records=load_hex(path)
    assert bytes(records.get(i,255) for i in range(len(image)))==image
    assert base[END:]==image[END:]
    print('Non-FF bytes:',END-base[:END].count(255),'->',END-image[:END].count(255))
