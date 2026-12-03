"""CPU-only unified-journal split configuration; DO NOT FLASH.

Extends the existing settings transaction to one 21-byte record per slot.
New EEPROM/RAM addresses are speculative. Extension code exceeds physical ROM.
"""
import sys
from pathlib import Path
from chatter_split_physical_core import image as base
from build_quadrature_probe import assemble

image=bytearray(base)

def patch(at,old,new):
    old,new=bytes.fromhex(old),bytes.fromhex(new)
    assert len(old)==len(new) and image[at:at+len(old)]==old,(hex(at),image[at:at+len(old)].hex(' '))
    image[at:at+len(new)]=new

# Extend the existing two-piece verified writer; marker commits last.
entry=assemble(0x1a18, '''
e4 12 39 e2 50 @bad
7e c1 02 1a b8
bad:
c3 22
e9 24 ec f9 74 ac 02 39 e2
''')
loop=assemble(0x1ab8, '''
next:
09 90 81 c0 8e 82 e0 12 39 e2 50 @bad
0e be d5 @next
02 1a 25
bad:
c3 22
''')
assert len(entry)<=25 and len(loop)<=25
image[0x1a18:0x1a31]=entry.ljust(25,b'\xff')
image[0x1ab8:0x1ad1]=loop.ljust(25,b'\xff')

blocks={
0x5100: '''
ee c0 e0 75 f0 15
loop:
e9 f8 12 3a c6 50 @io
75 83 81 8e 82 f0 09 0e d5 f0 @loop
d0 e0 ff f5 82 e0 b4 ac @invalid
a3 a3 e0 c3 94 d1 a3 e0 94 07 50 @invalid
8f 82 7e 13 12 3a 8c e0 6a 70 @invalid
a3 e0 6b 70 @invalid
e4 d3 22
io:
d0 e0 74 01 c3 22
invalid:
e4 c3 22
''',
0x5200: '''
ef c3 94 02 40 @prepare
ee c3 94 11 50 @bad
prepare:
90 81 9a e0 60 @bad
a3 e0 fc
90 81 c0 74 ac f0 a3 ec f0
78 61 7c c2 7a 0a 12 3d c7
78 b2 7c cc 7a 07 12 3d c7
ef 60 @gain
24 c3 f5 82 ee f0 80 @crc
gain:
75 82 c2 ee f0 a3 ed f0
crc:
90 81 c0 7e 13 12 3a 8c ea f0 a3 eb f0
90 81 9a e0 f9 12 1a 18 50 @bad
90 81 9a e0 64 15 f0 a3 e0 04 f0
78 c2 7c 61 7a 0a 12 3d c7
7c b2 7a 07 12 3d c7
90 82 14 e0 b4 47 @fine
02 3b df
fine:
a3 e0 70 @success
02 3b df
success:
02 3a 00
bad:
02 3a 82
''',
0x5300: '''
d0 e0 f8 d0 e0 fc 7c b2 7e 07
loop:
75 83 81 8c 82 e0 90 ff dc f0 0c de @loop
7e 10 e4 02 38 a6
''',
0x5400: '''
12 19 08
75 83 81 78 64 7c b2 7a 07 12 3d c7
90 81 9a e0 60 @locked
79 20 7e c0 12 51 00 70 @locked
e4 33 c0 e0
79 35 7e d8 12 51 00 d0 07 70 @locked
ef 70 @first_valid
50 @none
80 @second
first_valid:
50 @first
90 81 c1 e0 f5 f0 75 82 d9 e0 c3 95 f0
60 @locked
64 80 60 @locked
20 e7 @second
first:
90 81 c1 e0 04 fe 74 35 7f c2 80 @activate
second:
90 81 d9 e0 04 fe 74 20 7f da
activate:
90 81 9a f0 a3 ee f0
8f 00 7c 61 7a 0a 12 3d c7
7c b2 7a 07 12 3d c7 22
none:
90 81 9a 74 20 f0 a3 e4 f0 22
locked:
90 81 9a e4 f0 22
'''
}
sizes={}
for address,source in blocks.items():
    code=assemble(address,source)
    assert image[address:address+len(code)]==b'\xff'*len(code)
    image[address:address+len(code)]=code
    sizes[address]=len(code)
# Retire the old 107-byte setter, retaining its separate flags routine.
assert image[0x3c27:0x3c2a]==bytes.fromhex('90 81 9a')
image[0x3c27:0x3c92]=bytes.fromhex('02 52 00')+b'\xff'*(0x3c92-0x3c2a)
# Allow T selectors 0..15. Gain/hold/press validation remains upstream.
patch(0x3849,'b4 09','b4 10')
patch(0x1987,'d0 e0 f8','02 53 00')
patch(0x3ea2,'12 19 08','12 54 00')
print('shared blocks:',{hex(k):v for k,v in sizes.items()},'total',sum(sizes.values()))
print('old setter reclaimed',0x3c92-0x3c2a,'bytes after 3-byte jump')
print('CPU ONLY, extension code beyond physical ROM; unqualified RAM/EEPROM')
if __name__=='__main__' and len(sys.argv)==2:Path(sys.argv[1]).write_bytes(image)
