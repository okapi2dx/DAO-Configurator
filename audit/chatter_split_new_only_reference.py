"""CPU-only new-format journal without old record migration; DO NOT FLASH.

All fine gain/hold/debounce values from old journal are ignored. Existing
separate legacy settings remain. New EEPROM/RAM addresses are unqualified.
"""
import sys
from pathlib import Path
from chatter_split_physical_core import image as base
from chatter_split_shared_reference import blocks as shared_blocks
from build_quadrature_probe import assemble

image=bytearray(base)
def patch(at,old,new):
    old,new=bytes.fromhex(old),bytes.fromhex(new)
    assert len(old)==len(new) and image[at:at+len(old)]==old,(hex(at),image[at:at+len(old)].hex(' '))
    image[at:at+len(new)]=new

# Reuse the original EEPROM reader and both halves of the original writer.
patch(0x0543,'75 f0 0e','75 f0 15')
patch(0x3ec9,'b4 a9','b4 ac')
patch(0x3eda,'7e 0c','7e 13')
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
image[0x1a18:0x1a31]=entry.ljust(25,b'\xff')
image[0x1ab8:0x1ad1]=loop.ljust(25,b'\xff')

restore='''
79 20 7e c0 12 05 40 70 @ambiguous
33 c0 e0
79 35 7e d8 12 05 40 d0 07 70 @ambiguous
ef 70 @first_valid
50 @none
80 @second
first_valid:
50 @first
75 82 c1 e0 f5 f0 75 82 d9 e0 c3 95 f0
60 @ambiguous
64 80 60 @ambiguous
20 e7 @second
first:
7f c2 e4 80 @apply
second:
7f da 74 01
apply:
f5 f0 8f 00 7c 61 7a 0a 12 3d c7
7c b2 7a 07 12 3d c7 e5 f0 22
ambiguous:
74 fe 22
none:
74 ff 22
'''
init='''
90 81 b2 7e 07 e4
loop:
f0 a3 de @loop
12 55 00 22
'''
blocks={0x5200:shared_blocks[0x5200],0x5300:shared_blocks[0x5300],0x5500:restore,0x5600:init}
sizes={}
for at,source in blocks.items():
    code=assemble(at,source);assert image[at:at+len(code)]==b'\xff'*len(code)
    image[at:at+len(code)]=code;sizes[at]=len(code)
assert image[0x3c27:0x3c2a]==bytes.fromhex('90 81 9a')
image[0x3c27:0x3c92]=bytes.fromhex('02 52 00')+b'\xff'*(0x3c92-0x3c2a)
# Old restore body is no longer referenced; retain adjacent instructions at 2a32.
image[0x29df:0x2a32]=b'\xff'*(0x2a32-0x29df)
patch(0x3849,'b4 09','b4 10')
patch(0x1987,'d0 e0 f8','02 53 00')
patch(0x3e6c,'12 29 df','12 56 00')
patch(0x3e75,'74 04','74 20')
patch(0x3e8a,'81 81','81 c1')
patch(0x3e8f,'74 12','74 35')
patch(0x3e94,'81 8f','81 d9')
patch(0x3e99,'74 04','74 20')
print('new-only blocks:',{hex(k):v for k,v in sizes.items()},'total',sum(sizes.values()))
print('reclaimed original setter 104, original restore 83')
print('CPU ONLY; old fine gain/hold/debounce settings are ignored; no hardware qualification')
if __name__=='__main__' and len(sys.argv)==2:Path(sys.argv[1]).write_bytes(image)
