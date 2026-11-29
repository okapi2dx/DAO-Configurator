"""Exercise USB SET/GET, serial EEPROM journal and startup on one image."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_usb_journal_integration import build_usb_journal_integration
from verify_hold_debounce_core import INTEGRATION, run_fixture
from verify_milli_gain_probe import verify as verify_movement
from verify_usb_compaction_probe import CHECKS as USB_CHECKS


CHECKS = r"""
static int reboot(struct em8051 *c){
 init(c);readn=sentn=faults=0;readlimit=8;c->xwrite=wr;c->mPC=0x2381;c->mTickDelay=0;
 for(unsigned n=0;n<5000000&&c->mPC!=0x2384&&!faults&&!bus_faults;n++)tick(c);
 if(c->mPC!=0x2384||faults||bus_faults||c->mSFR[REG_SP]!=0xac||c->mSFR[REG_IE]!=0x80){
  fprintf(stderr,"boot pc=%04x faults=%u/%u sp=%02x\n",c->mPC,faults,bus_faults,c->mSFR[REG_SP]);return 0;
 }
 c->xwrite=xwrite;c->mLowerData[0x26]&=~4u;return 1;
}
static int get(struct em8051 *c,const uint8_t *expected){
 unsigned coarse=(expected[0]+256u*expected[1])/100;
 if(!request(c,0xa1,1,64)||sentn!=64||memcmp(sent,"DZP1",4)||sent[5]!=coarse||memcmp(sent+9,expected,10)){
  fprintf(stderr,"get bytes=%u coarse=%u wanted=%u fine=%u/%u\n",sentn,sent[5],coarse,sent[9],expected[0]);return 0;
 }
 return 1;
}
static int set(struct em8051 *c,unsigned tag,unsigned field,unsigned value,int accepted){
 uint8_t frame[64];make_frame(frame,c->mLowerData[0x5d]);frame[6]=tag;frame[7]=field;
 if(tag==0)frame[13]=value;
 frame[16]=value;frame[17]=value>>8;add_crc(frame+62,frame,62);
 if(!request(c,0x21,9,64)||!out(c,frame,1)||!!(c->mSFR[0xe1-128]&2)==accepted){
  fprintf(stderr,"set tag=%02x field=%u value=%u accepted=%d pc=%04x writes=%u faults=%u/%u E1=%02x\n",
      tag,field,value,accepted,c->mPC,tag_writes,faults,bus_faults,c->mSFR[0xe1-128]);return 0;
 }
 return 1;
}
static int record(unsigned slot,unsigned seq,const uint8_t *expected){
 uint8_t *p=eeprom+0x3f84+14*slot,crc[2];add_crc(crc,p,12);
 return p[0]==0xa9&&p[1]==seq&&!memcmp(p+2,expected,10)&&!memcmp(p+12,crc,2);
}
int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 uint8_t expected[10]={0xd0,7,15,0,0,0,0,0,0,0};
 memset(eeprom,255,sizeof eeprom);
 if(!reboot(&c)||!get(&c,expected)||ram[0x819a]!=4||ram[0x819b]!=0)return 1;
 for(unsigned field=0;field<9;field++){
  unsigned value=field?field*23:1234;
  if(field)expected[field+1]=value;else{expected[0]=value;expected[1]=value>>8;}
  if(!set(&c,0x54,field,value,1)||!record(field&1,field,expected)||!get(&c,expected)||
     !reboot(&c)||!get(&c,expected)){
   fprintf(stderr,"integration field=%u metadata=%02x/%02x\n",field,ram[0x819a],ram[0x819b]);return 1;
  }
 }
 expected[0]=0x14;expected[1]=5; /* legacy 1.3x -> 1300 */
 if(!set(&c,0x47,0,13,1)||!record(1,9,expected)||!get(&c,expected)||!reboot(&c)||!get(&c,expected))return 1;
 uint8_t saved[28];memcpy(saved,eeprom+0x3f84,28);
 if(!set(&c,0x54,0,2001,0)||!set(&c,0x54,1,256,0)||!set(&c,0x54,9,1,0)||
    memcmp(saved,eeprom+0x3f84,28)||!get(&c,expected))return 1;
 for(unsigned failure=1;failure<14;failure++){
  memcpy(eeprom+0x3f84,saved,28);if(!reboot(&c))return 1;
  model_corrupt_word=0x3f84+failure;
  if(!set(&c,0x54,1,254,0)||memcmp(ram+0x8161,expected,10)||memcmp(eeprom+0x3f92,saved+14,14))return 1;
  model_corrupt_word=0;
  if(!reboot(&c)||!get(&c,expected))return 1;
 }
 puts("PASS USB SET/GET and reboot for all nine settings, legacy gain, rejection and 13 write failures");
 memcpy(eeprom+0x3f84,saved,28);
 if(!reboot(&c))return 1;
 for(unsigned value=0;value<=50;value++){
  if(!set(&c,0,0,value,1)||!get(&c,expected)||sent[4]!=value||
     !reboot(&c)||!get(&c,expected)||sent[4]!=value||memcmp(saved,eeprom+0x3f84,28)){
   fprintf(stderr,"deadzone value=%u get=%u\n",value,sent[4]);return 1;
  }
 }
 if(!set(&c,0,0,51,0)||!get(&c,expected)||sent[4]!=50)return 1;
 if(!reboot(&c))return 1;
 unsigned previous_digital=sent[8];
 for(unsigned reverse=0;reverse<2;reverse++)for(unsigned digital=0;digital<2;digital++){
  if(!set(&c,0x52,0,reverse,1)||!get(&c,expected)||sent[7]!=reverse||sent[8]!=previous_digital||sent[4]!=50||
     !set(&c,0x44,0,digital,1)||!get(&c,expected)||sent[7]!=reverse||sent[8]!=digital||sent[4]!=50||
     !set(&c,0x54,9,1,0)||!get(&c,expected)||sent[7]!=reverse||sent[8]!=digital||
     !reboot(&c)||!get(&c,expected)||sent[7]!=reverse||sent[8]!=digital||memcmp(saved,eeprom+0x3f84,28)){
   fprintf(stderr,"reverse=%u digital=%u get=%u/%u\n",reverse,digital,sent[7],sent[8]);return 1;
  }
  previous_digital=digital;
 }
 /* A valid fine write with both flags enabled must retain both. */
 expected[2]=197;
 if(!set(&c,0x54,1,197,1)||!get(&c,expected)||sent[7]!=1||sent[8]!=1||sent[4]!=50||
    !reboot(&c)||!get(&c,expected)||sent[7]!=1||sent[8]!=1)return 1;
 puts("PASS all 51 deadzone values, independent flag transitions, rejected SET, fine write, and reboot");
 memset(eeprom,255,sizeof eeprom);
 const uint8_t a[10]={0xbc,1,15,1,2,3,4,5,6,7},b[10]={0xd2,4,120,7,6,5,4,3,2,1};
 const uint8_t defaults[10]={0xd0,7,15,0,0,0,0,0,0,0};
 for(unsigned delta=0;delta<256;delta++){
  uint8_t *p=eeprom+0x3f84;p[0]=0xa9;p[1]=250;memcpy(p+2,a,10);add_crc(p+12,p,12);
  p+=14;p[0]=0xa9;p[1]=250+delta;memcpy(p+2,b,10);add_crc(p+12,p,12);
  memcpy(saved,eeprom+0x3f84,28);
  int ambiguous=delta==0||delta==128;
  if(!reboot(&c)||!get(&c,ambiguous?defaults:delta<128?b:a)||
     (ambiguous&&(ram[0x819a]!=0||!set(&c,0x54,1,41,0)))||memcmp(saved,eeprom+0x3f84,28)){
   fprintf(stderr,"sequence delta=%u metadata=%02x\n",delta,ram[0x819a]);return 1;
  }
 }
 puts("PASS all 256 journal sequence differences including wraparound and ambiguous lock");
#ifdef PHYSICAL_ROM
 /* Deny an EEPROM transaction at each byte of either journal record. */
 for(unsigned fail=4;fail<32;fail++){
  model_deny_after_read=fail;
  if(!reboot(&c)||ram[0x819a]!=0||!get(&c,defaults)){
   fprintf(stderr,"read failure index=%u metadata=%02x reads=%u\n",fail,ram[0x819a],read_count);return 1;
  }
  model_deny_after_read=0;
  if(!set(&c,0x54,1,41,0)||tag_writes||memcmp(saved,eeprom+0x3f84,28))return 1;
 }
 puts("PASS 28 journal read failures lock writes and preserve both records");
#endif
 /* Simulate loss of power after each completed EEPROM write. */
 memset(eeprom,255,sizeof eeprom);
 uint8_t *p=eeprom+0x3f84;p[0]=0xa9;p[1]=15;memcpy(p+2,a,10);add_crc(p+12,p,12);
 memcpy(saved,eeprom+0x3f84,28);
 uint8_t changed[10];memcpy(changed,a,10);changed[2]=231;
 for(unsigned cut=1;cut<=15;cut++){
  memcpy(eeprom+0x3f84,saved,28);if(!reboot(&c))return 1;
  uint8_t frame[64];make_frame(frame,0);frame[6]=0x54;frame[7]=1;frame[16]=231;frame[17]=0;
  add_crc(frame+62,frame,62);
  model_cut_after_write=cut;
  if(!request(&c,0x21,9,64)||out(&c,frame,1)||tag_writes!=cut||bus_pending){
   fprintf(stderr,"power cut=%u writes=%u pending=%u\n",cut,tag_writes,bus_pending);return 1;
  }
  model_cut_after_write=0;
  if(!reboot(&c)||!get(&c,cut==15?changed:a)||memcmp(saved,eeprom+0x3f84,14)){
   fprintf(stderr,"restore after power cut=%u\n",cut);return 1;
  }
 }
 puts("PASS all 15 EEPROM write boundaries: interrupted saves retain previous or fully committed settings");
 return 0;
}
"""


def verify(work: Path, builder=build_usb_journal_integration, *, physical_rom=False, dma_safe=False) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    source = ('static unsigned model_corrupt_word,model_deny_after_read,model_cut_after_write;\n'
              + source.replace('bus_word>=0x3f90', 'bus_word>=0x3fa0'))
    source = source.replace('bus_pending_value=bus_value;', 'bus_pending_value=bus_value^(bus_word==model_corrupt_word);')
    source = source.replace('deny_address || busy_polls',
                            'deny_address || busy_polls || (model_deny_after_read && read_count==model_deny_after_read)')
    source = source.replace('tick(c);if(c->mSFR[REG_SP]>max_sp)',
                            'tick(c);if(model_cut_after_write && tag_writes==model_cut_after_write && !bus_pending && bus_mode==0)return 0; if(c->mSFR[REG_SP]>max_sp)')
    source = source.replace('(address>=0x8010&&address<=0x801f)',
                            '((address>=0x8010&&address<=0x8037)||(address>=0x8160&&address<=0x819b))')
    if dma_safe:
        source = source.replace('readlimit=64;memcpy(setup,frame,64);',
                                'readlimit=64;memcpy(setup,frame,64);memset(ram+0x8030,0,8);')
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        fixture, binary, exe = (root / name for name in ('verify.c', 'image.bin', 'verify.exe'))
        fixture.write_text(('#define PHYSICAL_ROM 1\n' if physical_rom else '') + source + CHECKS)
        binary.write_bytes(builder(work))
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(binary)], check=True)
        integrated = builder(work)
        timing_checks = (INTEGRATION.replace('0x8050', '0x8163')
                         .replace('0x8061', '0x8164').replace('0x8067', '0x816a'))
        if dma_safe:
            timing_checks = timing_checks.replace('0x8036', '0x818f')
        run_fixture(work, root, timing_checks, integrated)
        run_fixture(work, root, USB_CHECKS, integrated)
    verify_movement(work, builder=builder,
                    packed=True, page81=True, movement_only=True, dma_safe=dma_safe)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('--physical-rom', action='store_true')
    parser.add_argument('--dma-safe', action='store_true')
    args = parser.parse_args()
    if args.dma_safe:
        from build_rom_usb_journal_9668 import build_rom_usb_journal_9668
        verify(args.legacy_work.resolve(), builder=build_rom_usb_journal_9668, physical_rom=True, dma_safe=True)
    elif args.physical_rom:
        from build_rom_usb_journal import build_rom_usb_journal
        verify(args.legacy_work.resolve(), builder=build_rom_usb_journal, physical_rom=True)
    else:
        verify(args.legacy_work.resolve())
