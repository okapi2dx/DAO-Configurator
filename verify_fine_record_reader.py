"""Verify the fine timing EEPROM reader against real 8051 instructions."""

import argparse
from binascii import crc_hqx
from pathlib import Path
import subprocess
import tempfile

from build_fine_record_reader import RECORD_READ, build_fine_record_reader
from build_shared_eeprom_writer import build_shared_eeprom_writer
from fine_timing_record import TimingSettings, encode


CHECKS = r"""
static int read_slot(struct em8051 *c,unsigned offset,unsigned buffer,int deny) {
 init(c);
 c->mLowerData[1]=offset;c->mLowerData[6]=buffer;
 memset(ram+0x8161,0x55,10);
 deny_address=deny;
 faults=0;
 push_to_stack(c,0);push_to_stack(c,0x50);c->mPC=0x4100;
 for(unsigned n=0;n<10000000 && c->mPC!=0x5000 && !faults && !bus_faults;n++)tick(c);
 if(c->mPC!=0x5000||faults||bus_faults||c->mSFR[REG_SP]!=0xac||tag_writes)return -1;
 for(unsigned i=0;i<10;i++)if(ram[0x8161+i]!=0x55)return -1;
 return c->mSFR[REG_PSW]>>7;
}

int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 const uint8_t valid[14]={VALID_RECORD};
 const uint8_t bad_gain[14]={BAD_GAIN_RECORD};
 for(unsigned slot=0;slot<2;slot++){
  unsigned EEPROM=slot?0x12:0x04, buffer=slot?0x8e:0x80;
  memset(eeprom,255,sizeof eeprom);memcpy(eeprom+0x3f80+EEPROM,valid,14);
  if(read_slot(&c,EEPROM,buffer,0)!=1||memcmp(ram+0x8100+buffer,valid,14)){
   fprintf(stderr,"valid EEPROM record failed slot=%u pc=%04x faults=%u bus=%u\n",slot,c.mPC,faults,bus_faults);return 1;
  }
  for(unsigned i=0;i<14;i++)for(unsigned bit=0;bit<8;bit++){
   eeprom[0x3f80+EEPROM+i]^=(uint8_t)(1u<<bit);
   if(read_slot(&c,EEPROM,buffer,0)!=0)return 1;
   eeprom[0x3f80+EEPROM+i]^=(uint8_t)(1u<<bit);
  }
  if(read_slot(&c,EEPROM,buffer,1)!=0)return 1;
  memcpy(eeprom+0x3f80+EEPROM,bad_gain,14);
  if(read_slot(&c,EEPROM,buffer,0)!=0)return 1;
  static const unsigned gains[]={0,255,256,1791,1792,1999,2000,2001,2048,65535};
  for(unsigned i=0;i<sizeof gains/sizeof gains[0];i++){
   uint8_t *record=eeprom+0x3f80+EEPROM;
   memcpy(record,valid,14);
   record[2]=(uint8_t)gains[i];record[3]=(uint8_t)(gains[i]>>8);
   add_crc(record+12,record,12);
   if(read_slot(&c,EEPROM,buffer,0)!=(gains[i]<=2000))return 1;
  }
  memset(eeprom+0x3f80+EEPROM,255,14);
  if(read_slot(&c,EEPROM,buffer,0)!=0)return 1;
 }
 puts("PASS 8051 EEPROM read, both slots, 224 single-bit errors, 20 gain boundary checks, erased data and I2C failure");
 return 0;
}
"""


def verify(work: Path) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = source.replace('(address>=0x8010&&address<=0x801f)', '(address>=0x8180&&address<=0x819b)')
    valid = encode(TimingSettings(1234, 120, (3, 1, 0, 240, 8, 11, 9)), 5)
    bad = bytearray(valid)
    bad[2:4] = (2001).to_bytes(2, 'little')
    bad[-2:] = crc_hqx(bad[:-2], 0xFFFF).to_bytes(2, 'little')
    checks = CHECKS.replace('VALID_RECORD', ','.join(map(str, valid))).replace('BAD_GAIN_RECORD', ','.join(map(str, bad)))
    image = bytearray(build_shared_eeprom_writer(work))
    reader = build_fine_record_reader()
    image[RECORD_READ:RECORD_READ+len(reader)] = reader
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, binary, exe = (root / name for name in ('verify.c', 'image.bin', 'verify.exe'))
        fixture.write_text(source + checks)
        binary.write_bytes(image)
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(binary)], check=True)
    print(f'Record reader footprint: {len(reader)} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

