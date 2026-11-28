"""Verify the 8051 record writer with the existing serial EEPROM model."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_compact_settings_validation import build_compact_settings_validation
from build_fine_record_writer_probe import ENTRY, build_record_writer
from fine_timing_record import TimingSettings, encode


CHECKS = r"""
static int write_slot(struct em8051 *c,unsigned offset,const uint8_t *record) {
 init(c);
 c->mLowerData[1]=offset;
 memcpy(ram+0x8180,record,14);
 faults=0;
 push_to_stack(c,0);push_to_stack(c,0x50);c->mPC=0x4000;
 for(unsigned n=0;n<10000000 && c->mPC!=0x5000 && !faults && !bus_faults;n++)tick(c);
 if(c->mPC!=0x5000||faults||bus_faults||c->mSFR[REG_SP]!=0xac)return -1;
 return c->mSFR[REG_PSW]>>7;
}
int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 const uint8_t active[14]={ACTIVE};
 const uint8_t candidate[14]={CANDIDATE};
 for(unsigned slot=0;slot<2;slot++){
  unsigned destination=slot?0x12:0x04, previous=slot?0x04:0x12;
  memset(eeprom,255,sizeof eeprom);memcpy(eeprom+0x3f80+previous,active,14);
  if(write_slot(&c,destination,candidate)!=1||tag_writes!=15||
     memcmp(eeprom+0x3f80+destination,candidate,14)||
     memcmp(eeprom+0x3f80+previous,active,14))return 1;
  for(unsigned failure=1;failure<14;failure++){
   memset(eeprom,255,sizeof eeprom);memcpy(eeprom+0x3f80+previous,active,14);
   model_corrupt_word=0x3f80+destination+failure;
   if(write_slot(&c,destination,candidate)!=0||eeprom[0x3f80+destination]!=0||
      memcmp(eeprom+0x3f80+previous,active,14))return 1;
  }
  model_corrupt_word=0;
 }
 puts("PASS 8051 write/verify/commit-last, both EEPROM slots, all body-byte readback failures");
 return 0;
}
"""


def verify(work: Path, builder=build_compact_settings_validation, writer_builder=build_record_writer, entry=ENTRY) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = 'static unsigned model_corrupt_word;\n' + source.replace('bus_word>=0x3f90', 'bus_word>=0x3FA0')
    source = source.replace('bus_pending_value=bus_value;',
                            'bus_pending_value=bus_value^(bus_word==model_corrupt_word);')
    active = encode(TimingSettings(1000, 15, (0,) * 7), 4)
    candidate = encode(TimingSettings(1234, 120, (3, 1, 0, 240, 8, 11, 9)), 5)
    checks = CHECKS.replace('ACTIVE', ','.join(map(str, active))).replace('CANDIDATE', ','.join(map(str, candidate)))
    image = bytearray(builder(work))
    writer = writer_builder() if writer_builder else b''
    checks = checks.replace('c->mPC=0x4000;', f'c->mPC=0x{entry:04x};')
    if writer:
        image[entry:entry + len(writer)] = writer
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, binary, exe = (root / name for name in ('verify.c', 'image.bin', 'verify.exe'))
        fixture.write_text(source + checks)
        binary.write_bytes(image)
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(binary)], check=True)
    if writer:
        print(f'Record writer footprint: {len(writer)} bytes')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify(parser.parse_args().legacy_work.resolve())

