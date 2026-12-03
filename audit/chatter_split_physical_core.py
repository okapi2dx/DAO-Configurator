"""Experimental physical-ROM placement of split debounce core only.

This image is deliberately NOT exported as HEX: release thresholds are not
initialized, saved, restored or exposed to USB, and RAM is unqualified.
"""
import sys
from pathlib import Path
from chatter_split_core_probe import FW, build
from build_quadrature_probe import assemble

image=bytearray(build(FW/'legacy/work'))
assert image[0x3ca3:0x3caf]==bytes.fromhex('51 24 61 df')+b'\xff'*8
assert image[0x3f3b:0x3f40]==b'\xff'*5
assert image[0x3d6c:0x3d74]==bytes.fromhex('ff 90 81 60 e0 54 7f fc')

# Move the existing successful-settings tail; both addresses share an AJMP page.
image[0x3f3b:0x3f3f]=bytes.fromhex('51 24 61 df')
image[0x3ca3:0x3ca5]=bytes.fromhex('e1 3b')
helper=assemble(0x3ca5, '''
  ef 5d 70 @done
  e8 24 4e f5 82
done:
  22
''')
assert len(helper)==10
image[0x3ca5:0x3caf]=helper

# 8160 is initialized to zero and this routine writes only bits 0..6.  Omitting
# its redundant mask saves two bytes for a page-local ACALL to the helper.
core=assemble(0x3d6c, '''
ff 90 81 60 e0 fc
7d 01 7e 07 78 64 79 6b
key:
ef 6c 5d 60 @reset
88 82 91 a5 e0 fb 60 @accept
89 82 e0 04 c3 9b 50 @accept
2b f0 80 @next
accept:
ec 6d fc
reset:
89 82 e4 f0
next:
08 09 ed 23 fd de @key
90 81 60 ec f0 ef 54 80 4c 22
''')
assert len(core)==0x3dab-0x3d6c
image[0x3d6c:0x3dab]=core
print('CPU-only physical-ROM split core: 10 bytes helper + 4 bytes relocated tail')
print('WARNING incomplete: no split SET/GET, EEPROM or initialization')
if __name__ == '__main__' and len(sys.argv)==2:Path(sys.argv[1]).write_bytes(image)
