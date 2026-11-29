"""Execute the milli-sensitivity patch through the real REV9662 poll hook."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

from build_milli_gain_probe import build_milli_gain_probe
from verify_persistent_gain import verify as verify_saved_settings
from verify_quadrature_probe import CHECKS


GAIN_CASES = r"""
 for(unsigned gain=0;gain<=2000;gain++)for(unsigned direction=0;direction<2;direction++){
  movement_init(&c,0,0,127);
  ram[0x8053]=(uint8_t)gain;ram[0x8054]=(uint8_t)(gain>>8);
  if(!levels(&c,0,127))return 1;
  for(unsigned i=1;i<=24;i++){
   int total=(int)(i*gain)*(direction?-1:1);
   unsigned expected=(127+total/1000)&255;
   uint16_t remainder=(uint16_t)(total%1000);
   if(!levels(&c,cycle[(direction?0-i:i)&3],expected)||
      ram[0x8055]!=(uint8_t)remainder||ram[0x8056]!=(uint8_t)(remainder>>8)){
    fprintf(stderr,"milli gain=%u direction=%u step=%u expected=%u got=%u\n",
            gain,direction,i,expected,upper[11]);return 1;
   }
  }
  if(!axis_report(&c,upper[11]))return 1;
 }
 movement_init(&c,0,0,0);
 unsigned position=0, previous=0;
 uint32_t seed=0x13572468;
 int remainder=0;
 if(!levels(&c,cycle[0],0))return 1;
 for(unsigned i=0;i<32768;i++){
  seed=seed*1664525u+1013904223u;
  unsigned gain=(seed>>8)%2001;
  int direction=(seed&0x80000000u)?-1:1;
  unsigned phase=(previous+direction)&3;
  ram[0x8053]=(uint8_t)gain;ram[0x8054]=(uint8_t)(gain>>8);
  int total=remainder+direction*(int)gain;
  remainder=total%1000;position=(position+total/1000)&255;
  if(!levels(&c,cycle[phase],position)||
     ram[0x8055]!=(uint8_t)remainder||ram[0x8056]!=(uint8_t)((uint16_t)remainder>>8))return 1;
  previous=phase;
 }
 puts("PASS all 2001 gain values in both directions, plus 32768 fractional/reversal cases");
"""


def verify(work: Path, builder=build_milli_gain_probe, packed=False, page81=False,
           *, movement_only=False, dma_safe=False) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = source.replace('address<=0x801f', 'address<=0x8056')
    checks = CHECKS.replace('upper[0x8b-0x80]=axis;', '''ram[0x8053]=(uint8_t)(gain*100);
 ram[0x8054]=(uint8_t)(gain*100>>8);
 ram[0x8055]=ram[0x8056]=0;
 upper[0x8b-0x80]=axis;''')
    start = checks.index(' for(unsigned gain=0;gain<=20;')
    end = checks.index(' for(unsigned deadzone=1;', start)
    checks = (checks[:start] + GAIN_CASES + checks[end:]).replace('8400 gain steps, ', '')
    if packed:
        address = {'8053': '8061', '8054': '8062', '8055': '8072', '8056': '8073'}
        checks = re.sub(r'805[3-6]', lambda match: address[match[0]], checks)
        source = source.replace('address<=0x8056', 'address<=0x8074')
    if page81:
        checks = re.sub(r'80(?=6[0-9a-f]|7[0-4])', '81', checks)
        source = source.replace('(address>=0x8010&&address<=0x8074)',
                                '((address>=0x8010&&address<=0x8037)||(address>=0x8160&&address<=0x8174))')
    if dma_safe:
        checks = checks.replace('0x8035', '0x818e').replace('0x8036', '0x818f')
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        fixture, image, exe = (directory / name for name in ('check.c', 'image.bin', 'check.exe'))
        fixture.write_text(source + checks)
        image.write_bytes(builder(work))
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(image)], check=True)
    if not movement_only:
        verify_saved_settings(work, builder=builder, phase=True, reverse=True, digital=True, timing_readback=packed, packed_timing=packed, page81=page81)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

