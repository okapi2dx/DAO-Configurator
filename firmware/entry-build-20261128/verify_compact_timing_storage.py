"""Check every 8-bit timing value with the existing 8051 EEPROM bus fixture."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_compact_timing_storage import build_compact_timing_storage
from build_shared_eeprom_writer import build_shared_eeprom_writer


CHECKS = r"""
static int invoke(struct em8051*c,unsigned entry){
 push_to_stack(c,0);push_to_stack(c,0x50);c->mPC=entry;
 for(unsigned n=0;n<10000000 && c->mPC!=0x5000 && !faults && !bus_faults;n++)tick(c);
 if(c->mPC!=0x5000||faults||bus_faults||c->mSFR[REG_SP]!=0xac)return -1;
 return c->mSFR[REG_PSW]>>7;
}
int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 memset(eeprom,255,sizeof eeprom);
 init(&c);faults=0;
 if(invoke(&c,0x4340)!=1||ram[0x8163]!=15)return 1;
 for(unsigned i=1;i<8;i++)if(ram[0x8163+i])return 1;
 for(unsigned field=1;field<=8;field++){
  for(unsigned value=0;value<256;value++){
   init(&c);c.mLowerData[7]=field;c.mLowerData[6]=value;
   if(invoke(&c,0x4300)!=1||tag_writes!=1||ram[0x8162+field]!=value||
      eeprom[0x3f83+field]!=(value^(field==1?0xf0:0xff)))return 1;
   init(&c);
   if(invoke(&c,0x4340)!=1||ram[0x8162+field]!=value||tag_writes)return 1;
  }
 }
 init(&c);c.mLowerData[7]=1;c.mLowerData[6]=17;
 corrupt_word=0x3f84;
 if(invoke(&c,0x4300)!=0||ram[0x8163]!=0x73)return 1;
 corrupt_word=0;
 init(&c);deny_address=1;
 if(invoke(&c,0x4340)!=0||ram[0x8163]!=0x73)return 1;
 for(unsigned i=0;i<sizeof eeprom;i++)if((i<0x3f84||i>=0x3f8c)&&eeprom[i]!=255)return 1;
 puts("PASS all 2048 timing writes and restores, erased defaults, and failed I2C verification");
 return 0;
}
"""


def verify(work: Path) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = 'static unsigned corrupt_word;\n' + source
    source = source.replace('bus_pending_value=bus_value;', 'bus_pending_value=bus_value^(bus_word==corrupt_word);')
    source = source.replace('(address>=0x8010&&address<=0x801f)', '(address>=0x8163&&address<=0x8187)')
    image = bytearray(build_shared_eeprom_writer(work))
    sections = build_compact_timing_storage()
    for address, code in sections.items():
        image[address:address+len(code)] = code
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, binary, exe = (root / name for name in ('verify.c', 'image.bin', 'verify.exe'))
        fixture.write_text(source + CHECKS)
        binary.write_bytes(image)
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(binary)], check=True)
    print(f'Timing save/load footprint: {sum(map(len, sections.values()))} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

