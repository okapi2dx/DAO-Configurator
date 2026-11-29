"""Test the 8051 restore selector with the serial EEPROM fixture."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_fine_record_reader import RECORD_READ, build_fine_record_reader
from build_fine_record_restore import RESTORE_ENTRY, build_fine_record_restore
from build_shared_eeprom_writer import build_shared_eeprom_writer
from fine_timing_record import TimingSettings, encode


CHECKS = r"""
static int restore(struct em8051 *c,unsigned legacy) {
 init(c);
 ram[0x8030]=legacy;memset(ram+0x8161,0x55,10);
 ram[0x8160]=0x20;ram[0x816b]=0x30;
 faults=0;
 push_to_stack(c,0);push_to_stack(c,0x50);c->mPC=0x4200;
 for(unsigned n=0;n<10000000 && c->mPC!=0x5000 && !faults && !bus_faults;n++)tick(c);
 if(c->mPC!=0x5000||faults||bus_faults||c->mSFR[REG_SP]!=0xac||tag_writes||
    ram[0x8160]!=0x20||ram[0x816b]!=0x30)return -1;
 return c->mSFR[REG_ACC];
}

int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 const uint8_t a[14]={RECORD_A};
 const uint8_t b[14]={RECORD_B};
 static const unsigned deltas[]={0,1,2,127,128,129,254,255};
 for(unsigned index=0;index<sizeof deltas/sizeof deltas[0];index++){
  memset(eeprom,255,sizeof eeprom);
  memcpy(eeprom+0x3f84,a,14);memcpy(eeprom+0x3f92,b,14);
  eeprom[0x3f85]=250;eeprom[0x3f93]=(uint8_t)(250+deltas[index]);
  add_crc(eeprom+0x3f90,eeprom+0x3f84,12);
  add_crc(eeprom+0x3f9e,eeprom+0x3f92,12);
  unsigned expected=deltas[index]==0||deltas[index]==128?254:deltas[index]<128;
  unsigned actual=restore(&c,9);
  if(actual!=expected){fprintf(stderr,"delta=%u got=%u expected=%u\n",deltas[index],actual,expected);return 1;}
  if(expected<2 && memcmp(ram+0x8161,(expected?b:a)+2,10))return 1;
  if(expected==254 && ram[0x8161]!=0x55)return 1;
 }
 for(unsigned valid=0;valid<2;valid++){
  memset(eeprom,255,sizeof eeprom);memcpy(eeprom+0x3f84,a,14);memcpy(eeprom+0x3f92,b,14);
  eeprom[valid?0x3f84:0x3f92]^=1;
  if(restore(&c,9)!=valid||memcmp(ram+0x8161,(valid?b:a)+2,10))return 1;
 }
 memset(eeprom,255,sizeof eeprom);
 for(unsigned legacy=0;legacy<=20;legacy++){
  if(restore(&c,legacy)!=255||ram[0x8161]!=(uint8_t)(legacy*100)||
      ram[0x8162]!=(uint8_t)(legacy*100>>8)||ram[0x8163]!=15)return 1;
  for(unsigned key=0;key<7;key++)if(ram[0x8164+key])return 1;
 }
 puts("PASS selection of either valid slot, sequence wrap, ambiguous sequence and all legacy gains");
 return 0;
}
"""


def verify(work: Path, resident: bool = False) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = source.replace('(address>=0x8010&&address<=0x801f)', '(address>=0x8161&&address<=0x819b)')
    a = encode(TimingSettings(444, 15, (0,) * 7), 250)
    b = encode(TimingSettings(1234, 120, (3, 1, 0, 240, 8, 11, 9)), 13)
    checks = CHECKS.replace('RECORD_A', ','.join(map(str, a))).replace('RECORD_B', ','.join(map(str, b)))
    image = bytearray(build_shared_eeprom_writer(work))
    reader, restore = build_fine_record_reader(), build_fine_record_restore()
    image[RECORD_READ:RECORD_READ+len(reader)] = reader
    image[RESTORE_ENTRY:RESTORE_ENTRY+len(restore)] = restore
    if resident:
        from build_resident_record_restore import RESTORE_ENTRY as resident_entry, build_resident_record_restore
        image = build_resident_record_restore(work)
        checks = checks.replace('c->mPC=0x4200', f'c->mPC=0x{resident_entry:04x}')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, binary, exe = (root / name for name in ('verify.c', 'image.bin', 'verify.exe'))
        fixture.write_text(source + checks)
        binary.write_bytes(image)
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(binary)], check=True)
    print(f'Restore selector footprint: {len(restore)} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('--resident', action='store_true')
    args = parser.parse_args()
    verify(args.legacy_work.resolve(), args.resident)

