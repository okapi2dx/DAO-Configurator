"""Offline split-edge debounce sizing only; not an integrated firmware.

Uses existing 8164..816a press thresholds and hypothetical 81b2..81b8
release thresholds. The latter RAM allocation is NOT hardware qualified.
"""
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
FW=ROOT/'firmware/entry-build-20261128'
sys.path.insert(0,str(FW))
from build_quadrature_probe import assemble
from build_chatter_experiment import build

baseline=build(FW/'legacy/work')
old=baseline[0x3d6c:0x3dab]
assert len(old)==63 and old[:16]==bytes.fromhex('ff 90 81 60 e0 54 7f fc 7d 01 7e 07 78 64 79 6b')
code=assemble(0x5000, '''
ff 90 81 60 e0 54 7f fc
7d 01 7e 07 78 64 79 6b
key:
ef 6c 5d 60 @reset
ef 5d 70 @pressed
e8 24 4e f5 82 80 @threshold
pressed:
88 82
threshold:
e0 fb 60 @accept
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
if __name__ == '__main__':
    print('old core',len(old),'split core',len(code),'difference',len(code)-len(old))
    if len(sys.argv)==2:
        image=bytearray(65536)
        image[0x5000:0x5000+len(code)]=code
        Path(sys.argv[1]).write_bytes(image)
