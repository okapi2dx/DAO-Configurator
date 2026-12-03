import sys
from pathlib import Path

import build_delay50 as d

hid_light = __name__ == '__main__' and '--hid-light' in sys.argv
timing100 = hid_light or __name__ == '__main__' and '--timing100' in sys.argv
direct_led = timing100 or (__name__ == '__main__' and '--on-off' in sys.argv)
base=d.build()[1]
b=bytearray(base)
parts={}
def put(lo,hi,src):
    code=d.assemble(lo,src)
    print(f'{lo:04x}: {len(code)}/{hi-lo}', flush=True)
    assert len(code)<=hi-lo
    b[lo:hi]=code.ljust(hi-lo,b'\xff')
    parts[lo]=len(code)

# Restore and validate the four LED settings by reusing the existing K feature.
put(0x52f,0x540,'b9 c8 @hi\nb4 80 00 22\nhi:\nb9 cb @other\nb4 08 00 22\nother:\n02 22 10')
put(0x2210,0x2220,'b9 cc @flags\nb4 65 00 22\nflags:\nb9 cd @existing\nb4 08 00 22\nexisting:\n41 7f')
put(0x21e0,0x2210,'''
79 c0
next:
e9 f8 12 3a c6 50 @default
12 05 2f 40 @store
default:
e4 b9 cc @store
74 64
store:
f5 f0 12 23 20 f5 82 75 83 81 e5 f0 f0
09 b9 d2 @next
90 81 9e e4 f0
12 1f 35 02 16 d1
''')
pos=b.index(bytes.fromhex('12 22 7f'),0x2220,0x2268)
put(pos,pos+3,'12 05 2f')


# Preserve OUT packet intake and acknowledgement; skip the obsolete LED mask stores.
assert b[0x1e16:0x1e24]==bytes.fromhex('78 98 06 e6 c3 94 c8 50 03 02 1f 19 76 c8')
put(0x1e16,0x1e24,'02 1e 24')
assert b[0x2e48:0x2e54]==bytes.fromhex('e4 78 98 f6 78 8e a6 4a 78 8f a6 4b')
put(0x2e48,0x2e54,'80 0a')

# Remove the mode-2 report selection before using its retired descriptor slot.
assert b[0x18b4:0x18b9]==bytes.fromhex('78 86 e6 b4 02')
put(0x18b4,0x18c8,'02 18 c8')
assert b[0x4d8:0x4da]==bytes.fromhex('66 01')
put(0x4d8,0x4da,'32 00')

pins=(0xb7,0x87,0xb0,0x94,0x92,0x86,0x90)
start_led_pin, select_led_pin, turntable_led_pin = 0x93, 0x91, 0x95
if direct_led:
    # Retired descriptor/routine slots. The timer and hold hooks still use
    # 0651 and 06d0 and are installed below.
    for lo,hi in ((0x5a1,0x707),(0x1e9d,0x1eec),(0x1f35,0x1f83)):
        b[lo:hi]=bytes([255])*(hi-lo)
    put(0x1f35,0x1f38,'02 22 95')
    # Preserve the current register bank. Use B for the flags and load R0
    # only for the upper-IRAM START/SELECT bits.
    key_outputs='\n'.join(f'a2 {0xe0+i:02x} 92 {pin:02x}' for i,pin in enumerate(pins))
    put(0x5a1,0x651,'''
    c0 d0 c0 e0 c0 f0 c0 82 c0 83 e8 c0 e0
    90 81 fc e0 f5 f0 a2 e2 b3 92 95
    90 81 60 e0 30 f0 @keys
    f4
keys:
    30 f1 @keyout
    e4
keyout:
    ''' + key_outputs + '''
    78 93 e6 30 f0 @aux
    f4
aux:
    30 f1 @auxout
    e4
auxout:
    a2 e0 92 93 a2 e1 92 91
    d0 e0 f8 d0 83 d0 82 d0 f0 d0 e0 d0 d0 02 22 d0
    ''')
    put(0x23de,0x23e1,'12 05 a1')
else:
    # State per key: duty, fractional fade error low and high. Divide once per
    # scan, then distribute the fractional decrement independently for each key.
    put(0x1f35,0x1f83,'''
    90 81 42 7e 1c e4
    clear:
    f0 a3 de @clear
    02 22 95
    ''')
    put(0x5a1,0x661,'''
    90 81 fb e0 fb a3 e0 ff
    90 81 60 e0 54 7f fe
    78 93 e6 54 03 f5 f0
    ef 30 e0 @normal
    ee 64 7f fe
    63 f0 03
    normal:
    ef 30 e1 @pack
    7e 7f 75 f0 03 7b 00
    pack:
    a2 f0 ee 92 e7 fe
    e5 f0 c3 13 ff
    90 81 fa e0 c3 13 fc
    75 82 f7 e0 92 e7 fd
    7a 00 eb f9 ec 70 @ready
    ed 60 @instant
    ed f5 f0 eb 84 fa a9 f0 80 @ready
    instant:
    7a 64 79 00
    ready:
    90 81 42 78 09
    key:
    ef c3 13 ff ee 13 fe 50 @fade
    eb f0 a3 e4 f0 a3 f0 80 @next
    fade:
    e0 c0 e0 a3 e0 29 f0 a3 e0 34 00 f0
    15 82 e0 c3 9d f5 f0 a3 e0 9c 40 @whole
    f0 15 82 e5 f0 f0 a3 d0 e0 60 @subtract
    14 80 @subtract
    whole:
    d0 e0
    subtract:
    f5 f0 15 82 15 82 e5 f0 c3 9a 50 @store
    e4
    store:
    f0 a3 a3
    next:
    a3 d8 @key
    22
    ''')
    # The stock tick advances the fade and drives the lamps. Save the
    # foreground registers around the new work, then run the original timer path.
    put(0x661,0x6b0,'''
    c0 d0 c0 e0 c0 f0 c0 82 c0 83
    c0 00 c0 01 c0 02 c0 03 c0 04 c0 05 c0 06 c0 07
    75 d0 00 12 05 a1
    12 06 b0
    d0 07 d0 06 d0 05 d0 04 d0 03 d0 02 d0 01 d0 00
    d0 83 d0 82 d0 f0 d0 e0 d0 d0 02 22 d0
    ''')
    put(0x23de,0x23e1,'12 06 61')
    # Advance the output phase once per stock scan, including when USB transfers
    # keep the main loop busy. Step 37 visits all 100 slots before repeating
    # and spreads on-pulses throughout the cycle. No sub-tick timer reads.
    channels='\n'.join(f'75 82 {0x42+3*i:02x} e0 b5 f0 00 b3 92 {pin:02x}' for i,pin in enumerate(pins))
    put(0x6b0,0x6d0,'''
    c0 d0 c0 e0 c0 f0 c0 82 c0 83
    90 81 5d e0 24 25 f5 f0 c3 94 64 50 @phase
    e5 f0
    phase:
    f0 04 f5 f0 02 1e 9d
    ''')
    put(0x1e9d,0x1eec,channels+' 02 1f 60')
    put(0x1f50,0x1f60,'''
    d0 83 d0 82 d0 f0 d0 e0 d0 d0 22
    ''')
    # Physical START was identified by toggling the former turntable output
    # (P1.3) on the connected REV966F. SELECT keeps its previous output.
    # The approximately 320 ms blink on the physical turntable identifies P1.5.
    put(0x1f60,0x1f83,f'''
    75 82 57 e0 b5 f0 00 b3 92 {start_led_pin:02x}
    75 82 5a e0 b5 f0 00 b3 92 {select_led_pin:02x}
    75 82 fc e0 20 e2 @off
    02 06 f2
    off:
    c2 {turntable_led_pin:02x} 02 1f 50
    ''')
    # Field 14 stores twice the dimming percentage plus the hold-extension bit.
    # With old records (0 or 1) the turntable still defaults to full brightness.
    put(0x6f2,0x707,f'''
    75 82 fd e0 c3 13 f4 24 65 40 @compare
    e4
    compare:
    b5 f0 00 b3 92 {turntable_led_pin:02x} 02 1f 50
    ''')
    # Advance the same phase between scans too. Check the scan flag first so
    # a pending input tick has priority. The writer preserves registers and
    # the polling loop continues servicing USB without waiting for PWM.

    assert b[0x37f7:0x3800] == bytes.fromhex('20 cf 03 02 23 aa 02 23 de')
    assert b[0x1f42:0x1f48] == bytes([255])*6
    put(0x1f42,0x1f48,'12 06 b0 02 23 aa')
    put(0x37fa,0x37fd,'02 1f 42')
for at in (0x23f6,0x241f):
    assert b[at:at+3]==bytes.fromhex('12 1e 16')
put(0x1e9a,0x1e9d,'02 1e ec')
# The old timed indicator routine also writes three shared key pins and
# blanks four others. Leave its auxiliary pins and branch offsets intact.
from sys import path as search_path
search_path.insert(0,str(Path(__file__).resolve().parents[1]/'firmware/entry-build-20261128/legacy/work'))
from trace8051 import decode
pc=0x1e24
while pc<0x1f19:
    if pc==0x1e9a: pc=0x1eec
    instruction=decode(b,pc)
    if b[pc] in (0xc2,0xd2) and b[pc+1] in (*pins,0xc3,start_led_pin,select_led_pin,turntable_led_pin):
        b[pc:pc+2]=bytes(2)
    pc+=instruction['length']
assert pc==0x1f19
# 40 samples at 8108..812f and 10 at 8138..8141; cursor/output
# follow the LED state, outside the two low USB report windows.
def operand(start,end,old,new):
    before=bytes.fromhex(old)
    loc=b.index(before,start,end)
    assert b.find(before,loc+1,end)==-1
    b[loc:loc+len(before)]=bytes.fromhex(new)
operand(0x2295,0x22d0,'90 81 01 78 2f','90 81 08 78 28')
operand(0x2295,0x22d0,'75 82 38 78 03','75 82 38 78 0a')
loc=b.index(bytes.fromhex('a3 f0 15 82 e4 f0 02 23 30'),0x2295,0x22d0)
put(loc,0x22d0,'75 82 5f f0 15 82 e4 f0 02 23 30')
put(0x2268,0x227a,'e0 24 08 b4 30 00 40 @mapped\n24 08\nmapped:\nf5 82 22')
operand(0x22d0,0x2320,'90 81 3b','90 81 5e')
operand(0x22d0,0x2320,'90 81 3c','90 81 5f')
operand(0x22d0,0x2320,'75 82 3b','75 82 5e')
for addr in (0x2340,0x2350):
    operand(addr,addr+16,'75 82 3c','75 82 5f')
# Field 14 is unused by the 11-key layout. Value 1 adds 250 ms.
# Latch this extension on each accepted step. Consume it once when the
# original countdown reaches one, retaining the analog 10 ms stop detector.
put(0x3bcd,0x3bd0,'12 1f 19')
put(0x1f19,0x1f35,'90 81 fd e0 54 01 90 81 9f f0 90 81 63 22')
# Treat extending and decrementing the countdown as one operation.
put(0x22d0,0x22d3,'12 06 51')
put(0x651,0x661,'c0 a8 c2 af 12 1e f3 d0 a8 22')
# Timer0 expires independently of the configured analog axis hold.
# Preserve the OEM sensor cleanup but let the scan tick end analog hold.
assert b[0x2cc8:0x2ccb]==bytes.fromhex('12 3a 24')
put(0x2cc8,0x2ccb,'12 06 d0')
put(0x6d0,0x6f2,'''
c0 e0 c0 82 c0 83
12 21 87 70 @digital
e4 f5 6a f5 6d 90 80 33 f0 a3 f0 02 3a 39
digital:
d0 83 d0 82 d0 e0 02 3a 24
''')
put(0x1eec,0x1ef3,'e5 2b a2 e5 92 c2 22')
put(0x1ef3,0x1f19,'''
c0 d0 c0 e0 c0 82 c0 83
90 81 74 e0 b4 01 @done
75 82 9f e0 60 @done
e4 f0 75 82 74 74 fb f0
done:
d0 83 02 1f 2b
''')
put(0x1f2b,0x1f35,'d0 82 d0 e0 d0 d0 02 3b e8')
if timing100:
    # Timer0 clears the hardware decoder state. The 1 ms hold path owns
    # direction and remaining time in both input modes.
    put(0x6d0,0x6f2,'''
        c0 e0 c0 82 c0 83
        e4 f5 6a f5 6d 90 80 33 f0 a3 f0 02 3a 39
    ''')

    # 100 bytes across four windows. Keep both USB DMA windows, the
    # 815e/815f ring state, and EEPROM staging at 8180 intact.
    put(0x2268,0x227a,'02 06 61')
    put(0x661,0x6a0,'''
        e0 24 08 b4 30 00 40 @mapped
        24 08 b4 5e 00 40 @mapped
        24 7a b4 ea 00 40 @mapped
        24 8b
    mapped:
        f5 82 22
    ''')
    start=b.index(bytes.fromhex('90 81 08 78 28'),0x2295,0x22d0)
    put(start,0x22d0,'02 06 a0')
    put(0x6a0,0x6cb,'''
        90 81 08 78 28 12 06 cb
        75 82 38 78 26 12 06 cb
        75 82 d8 78 12 12 06 cb
        75 82 75 78 04 12 06 cb
        75 82 5f f0 15 82 e4 f0 02 23 30
    ''')
    # Loop follows the initialization tail. The caller supplies A and R0.
    put(0x6cb,0x6d0,'fill:\nf0 a3 d8 @fill\n22')
    operand(0x227f,0x2295,'b4 33 00','b4 65 00')
    # Keep the original markers for 0..50. Use 0x33..0x64 for 51..100,
    # disjoint from the old compact report tags C7/C8/C9.
    put(0x16ea,0x170b,'''
        90 81 ef e0 ff a3 e0 90 ff dc cf f0 ef f0
        90 81 9c e0 b4 33 00 50 @emit
        44 80
    emit:
        90 ff dc f0 02 1d 98
    ''')
    # The second journal buffer (81d8..81ec) is read only at boot.
    # Initialize the ring after that read, including the no-record path.
    operand(0x21e0,0x2210,'12 1f 35','00 00 00')
    put(0x3ea2,0x3ea5,'12 1e 9d')
    put(0x1e9d,0x1ea3,'12 19 08 02 22 95')

    # T/1 carries the low countdown in R6 and an optional +250 in R5.
    put(0x3911,0x391a,'02 1e a3')
    put(0x1ea3,0x1ec0,'''
        ef 60 @accept
        ed 60 @accept
        bf 01 @reject
        bd 01 @reject
        be fb 00 50 @reject
        accept:
        02 3c 27
        reject:
        02 3a 82
    ''')
    # Store the extension alongside the low byte in the same CRC-protected
    # record. The last release threshold uses bits 0..4. Bit 6 marks the
    # new encoding so historical records retain their keyboard-slot flag.
    put(0x3c66,0x3c69,'12 1e c0')
    put(0x1ec0,0x1eec,'''
        90 81 fd e0
        bf 01 @getbit
        ed
        getbit:
        a2 e0
        pack:
        75 82 d2 e0 44 40 92 e7 f0 90 81 c0 22
    ''')
    put(0x1d7f,0x1d82,'02 1f 38')
    put(0x1f38,0x1f60,'''
        12 3d c7 90 81 b8 e0 30 e6 @done
        a2 e7 54 1f f0 75 82 fd e0 92 e0 f0
        done:
        22
    ''')
if hid_light:
    # Replace the local LED driver with the numbered joystick descriptor.
    normal=base[0x56f:0x5a1]
    outputs=bytearray()
    for ordinal in range(1,12):
        outputs.extend(bytes.fromhex(f'05 0a 09 {ordinal:02x} a1 02 05 08 09 4b'))
        if ordinal==1:
            outputs.extend(bytes.fromhex('75 01'))
        outputs.extend(bytes.fromhex('91 02 c0'))
    descriptor=normal[:6]+bytes.fromhex('85 01')+normal[6:-2]+outputs+bytes.fromhex('75 05 91 01 c0 c0')
    end=0x56f+len(descriptor)
    assert end<=0x63b
    b[0x56f:0x651]=descriptor.ljust(0x651-0x56f,b'\xff')
    for at in (0x46b,0x4d8):
        b[at:at+2]=len(descriptor).to_bytes(2,'little')
    operand(0x18c8,0x18d3,'75 47 32',f'75 47 {len(descriptor):02x}')
    put(0x1551,0x155b,'90 ff dc 74 01 f0 02 36 0e')
    put(0x326a,0x3270,'12 15 51 75 fa 06')
    put(0x23de,0x23e1,'12 22 d0')

    # These routines contain only relative local branches and absolute
    # external transfers. Move before restoring the stock timeout/fallback.
    for old,new,caller in ((0x1e9d,0x701,0x3ea2),(0x1ea3,end,0x3911),
                           (0x1ec0,0x6e5,0x3c66),(0x1ef3,0x67c,0x655)):
        size=parts[old]
        assert b[new:new+size]==bytes([255])*size
        assert b[caller+1:caller+3]==old.to_bytes(2,'big')
        b[new:new+size]=b[old:old+size]
        b[caller+1:caller+3]=new.to_bytes(2,'big')
    b[0x1e16:0x1f19]=base[0x1e16:0x1f19]
    b[0x2e48:0x2e54]=base[0x2e48:0x2e54]
    # Start in local input mode until the first USB output report.
    assert b[0x18b7:0x18be]==bytes([255])*7
    operand(0x3ea2,0x3ea5,'12 07 01','12 18 b7')
    put(0x18b7,0x18be,'78 98 76 c8 02 07 01')
    # The stock LED mask drives seven pins from the first byte and
    # three pins from the second byte. Preserve the OEM pin ordering.
    low=' '.join(f'a2 {0xe0+i:02x} 92 {pin:02x}' for i,pin in enumerate(pins))
    # Keep stock host mask ordering and its inactivity counter. After
    # timeout use debounced local buttons. Apply saved flags to both sources.
    put(0x1e16,0x1e24,'02 1e 9a')
    put(0x1e9a,0x1f19,'''
        c0 82 c0 83 c0 f0
        90 81 fc e0 f5 f0 a2 e2 b3 92 95
        78 98 e6 b4 c8 @advance
        80 @local
        advance:
        06 e6 b4 c8 @host
        local:
        78 84 e6 60 @idle
        16 c2 96 80 @buttons
        idle:
        d2 96
        buttons:
        e5 2b a2 e5 92 c2 e5 2c a2 e4 92 c3
        78 93 e6 a2 e0 92 e2
        54 06 ff
        90 81 60 e0 80 @apply
        host:
        78 8f e6 ff a2 e0 92 c3 18 e6
        apply:
        12 1f 50
        d0 f0 d0 83 d0 82 22
    ''')
    put(0x1f50,0x1f83,'''
        12 22 6b
    ''' +low+'''
        ef 12 22 6b a2 e1 92 91 a2 e2 92 93 22
    ''')
    put(0x226b,0x227a,'''
        30 f0 @enabled
        f4
        enabled:
        30 f1 @done
        e4
        done:
        22
    ''')
for at in (0x433,0x4a0): b[at:at+2]=bytes.fromhex("75 96" if hid_light else "73 96" if timing100 else "71 96" if direct_led else "70 96")
assert b[0x3f40:]==base[0x3f40:]
path=d.BUILD/('DAO_SS001_HID_LIGHT_BOARD_LED_REV9675.hex' if hid_light else 'DAO_SS001_TIMING100_REV9673.hex' if timing100 else 'DAO_SS001_LED_ONOFF_REV9671.hex' if direct_led else 'DAO_SS001_LED_REFRESH_REV9670B.hex')
d.write_phase_hex(bytes(b),path)
records=d.load_hex(path)
assert bytes(records.get(i,255) for i in range(len(b)))==bytes(b)
print(path, 'ROM non-FF',0x3f40-b[:0x3f40].count(255))
