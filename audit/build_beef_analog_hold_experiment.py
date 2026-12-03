from pathlib import Path
import sys
sys.path.insert(0,'audit')
from build_beef_debounce_experiment import build
from build_quadrature_probe import assemble
from build_phase_probe import write_phase_hex
image=bytearray(build(entry_usb=True))
arm=assemble(0x16b1,'''
90 81 63 e0 60 @gain
ef 30 e7 @positive
74 20 80 @latch
positive:
74 10
latch:
12 3b cb
90 81 e1 74 01 f0
15 82 e4 f0
gain:
02 3d 00
''')
print('arm',len(arm))
tick=assemble(0x1567,'''
90 81 8f e0 70 @digital
c0 a8 c2 af c0 d0 e8 c0 e0
90 81 63 e0 60 @exit
90 81 e1 e0 60 @no_motion
e4 f0 80 @exit
no_motion:
90 81 74 e0 60 @exit
14 f0
90 81 e0 e0 04 c3 94 0a 40 @below
f0
90 80 37 e0 b4 10 @negative
78 8b 06 80 @exit
negative:
78 8b 16 80 @exit
below:
24 0a f0
exit:
02 16 dc
digital:
90 81 74 02 3d d5
''')
print('tick',len(tick))
assert len(arm)<=0x20 and len(tick)<=0x52
assert image[0x16b1:0x170b]==b'\xff'*90
image[0x16b1:0x16b1+len(arm)]=arm
init=assemble(0x16d1, '90 81 e0 e4 f0 a3 f0 02 19 7b')
assert image[0x16d1:0x16d1+len(init)]==b'\xff'*len(init)
image[0x16d1:0x16d1+len(init)]=init
assert image[0x29df:0x29e2]==bytes.fromhex('12 19 7b')
image[0x29df:0x29e2]=bytes.fromhex('12 16 d1')
cleanup=bytes.fromhex('d0 e0 f8 d0 d0 d0 a8 d0 83 d0 82 d0 e0 22')
assert image[0x16dc:0x16dc+len(cleanup)]==b'\xff'*len(cleanup)
image[0x16dc:0x16dc+len(cleanup)]=cleanup
assert image[0x1567:0x1567+len(tick)]==b'\xff'*len(tick)
image[0x1567:0x1567+len(tick)]=tick
assert image[0x3a53:0x3a56]==bytes.fromhex('02 3d 00')
image[0x3a53:0x3a56]=bytes.fromhex('02 16 b1')
assert image[0x3dd2:0x3dd5]==bytes.fromhex('90 81 74')
image[0x3dd2:0x3dd5]=bytes.fromhex('02 15 67')
write_phase_hex(image,Path('app/build/DAO_SS001_BEEF_ANALOG_HOLD_EXPERIMENT.hex'))
print('baseline',sum(b!=255 for b in build(entry_usb=True)[:0x3f40]))
print('candidate',sum(b!=255 for b in image[:0x3f40]))
