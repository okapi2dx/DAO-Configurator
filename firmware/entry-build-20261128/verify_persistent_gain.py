"""Run the gain candidate on the prior synthetic USB and GPIO model."""
from pathlib import Path
import re
import subprocess
import tempfile

from build_persistent_gain_probe import build_persistent_gain_probe


CHECKS = r"""
static int reboot(struct em8051 *c,unsigned gain){
 init(c);readn=sentn=faults=0;readlimit=8;c->xwrite=wr;c->mPC=0x2381;c->mTickDelay=0;
 for(unsigned n=0;n<300000&&c->mPC!=0x2384&&!faults&&!bus_faults;n++)tick(c);
 if(c->mPC!=0x2384||faults||bus_faults||ram[0x8030]!=gain||ram[0x8031]!=0||
    c->mSFR[REG_SP]!=0xac||c->mSFR[REG_IE]!=0x80) {
  fprintf(stderr,"boot expected=%u actual=%u pc=%04x fault=%u/%u\n",gain,ram[0x8030],c->mPC,faults,bus_faults);return 0;
 }
 c->xwrite=xwrite;c->mLowerData[0x26]&=~4u;return 1;
}
static int get(struct em8051 *c,unsigned gain){
 return request(c,0xa1,1,64)&&sentn==64&&!memcmp(sent,"DZP1",4)&&sent[5]==gain;
}
int main(int argc,char **argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;uint8_t frame[64];
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 for(unsigned gain=0;gain<=20;gain++){
  memset(eeprom,255,sizeof eeprom);init(&c);make_frame(frame,12);
  frame[6]=0x47;frame[16]=gain;frame[17]=0;add_crc(frame+62,frame,62);
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||ram[0x8030]!=gain||
      (eeprom[0x3f81]&63)!=gain||eeprom[0x3f80]!=255||!get(&c,gain)||!reboot(&c,gain)||!get(&c,gain)){
      fprintf(stderr,"gain %u saved=%02x ram=%d writes=%u pc=%04x\n",gain,eeprom[0x3f81],ram[0x8030],tag_writes,c.mPC);return 1;}
 }
 for(unsigned t=0;t<=50;t++){
  init(&c);make_frame(frame,t);frame[6]=0;add_crc(frame+62,frame,62);
  unsigned saved=eeprom[0x3f81];
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||eeprom[0x3f81]!=saved||
     (eeprom[0x3f80]&63)!=t||!reboot(&c,20)||!get(&c,20)||c.mLowerData[0x5d]!=t){
     fprintf(stderr,"deadzone preservation failure %u\n",t);return 1;
  }
 }
 for(unsigned gain=21;gain<=50;gain++){
  init(&c);make_frame(frame,12);frame[6]=0x47;frame[16]=gain;frame[17]=0;add_crc(frame+62,frame,62);
  unsigned before=eeprom[0x3f81];ram[0x8030]=20;
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||eeprom[0x3f81]!=before||ram[0x8030]!=20)return 1;
 }
 puts("PASS gain USB, EEPROM, readback and reboot for 21 values; 51 deadzone updates; invalid gain rejection");return 0;
}
"""


def verify(work: Path, builder=build_persistent_gain_probe, phase: bool = False, reverse: bool = False, digital: bool = False, aliased_usb: bool = False, dma_reset: bool = False, restore_rejected: bool = True, scan_count: bool = False, timing_readback: bool = False, packed_timing: bool = False, connected_timing: bool = False, ram_probe: bool = False, page81: bool = False, ram_retention: bool = False) -> None:
    source = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text()
    source = source.split('static void make_record(', 1)[0]
    source = source.replace('(address>=0x8010&&address<=0x801f)',
                            '(address>=0x8010&&address<=0x8037)')
    if aliased_usb:
        source = source.replace('return ram[a];', 'return ram[a>=0x820e && a<=0x824d ? a-0x200 : a];')
        source = source.replace('ram[address]=value;stage_writes++;',
                                'ram[address>=0x820e && address<=0x824d ? address-0x200 : address]=value;stage_writes++;')
    if dma_reset:
        source = source.replace('readlimit=64;memcpy(setup,frame,64);',
                                'readlimit=64;memcpy(setup,frame,64);memset(ram+0x8030,0,8);')
    if connected_timing:
        source = source.replace('address<=0x8037)', 'address<=0x8074)')
    if ram_retention:
        source = source.replace('(address>=0x8010&&address<=0x8037)',
                                '((address>=0x8010&&address<=0x8037)||(address>=0x8160&&address<=0x8174)||(address>=0x8180&&address<=0x819b))')
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp)
        fixture, image, exe = (path / n for n in ('check.c', 'image.bin', 'probe.exe'))
        checks = CHECKS
        if phase:
            checks = checks.replace(
                'return request(c,0xa1,1,64)&&sentn==64&&!memcmp(sent,"DZP1",4)&&sent[5]==gain;',
                """for(unsigned phase=0;phase<4;phase++){
                    sentn=0;
                    c->mSFR[0xb0-0x80]=(unsigned char)(0xe7|((phase&2)<<2)|((phase&1)<<4));
                    if(!request(c,0xa1,1,64)||sentn!=64||memcmp(sent,"DZP1",4)||
                       sent[4]!=c->mLowerData[0x5d]||sent[5]!=gain||sent[6]!=phase)return 0;
                    for(unsigned i=7;i<64;i++)if(sent[i]!=0)return 0;
                }
                return 1;""",
            )
        if reverse:
            checks = checks.replace('for(unsigned i=7;i<64;i++)if(sent[i]!=0)return 0;',
                                    'if(sent[7]!=ram[0x8035])return 0;'
                                    'for(unsigned i=8;i<64;i++)if(sent[i]!=0)return 0;')
            checks = checks.replace(' puts("PASS gain USB', r"""
 for(unsigned value=0;value<2;value++){
  init(&c);ram[0x8030]=20;ram[0x8035]=value^1;
  make_frame(frame,12);frame[6]=0x52;frame[16]=value;frame[17]=0;add_crc(frame+62,frame,62);
  unsigned dz=eeprom[0x3f80],gain=eeprom[0x3f81];
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||ram[0x8035]!=value||
     ram[0x8030]!=20||eeprom[0x3f82]!=(value?0xc1:0x80)||eeprom[0x3f80]!=dz||
     eeprom[0x3f81]!=gain||!get(&c,20)||!reboot(&c,20)||ram[0x8035]!=value||!get(&c,20))return 1;
 }
 init(&c);make_frame(frame,12);frame[6]=0x52;frame[16]=2;frame[17]=0;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||eeprom[0x3f82]!=0xc1)return 1;
 eeprom[0x3f82]=0xff;
 if(!reboot(&c,20)||ram[0x8035]!=0)return 1;
 puts("PASS direction SET, GET, EEPROM, reboot, invalid and erased values");
 puts("PASS gain USB""")
        if digital:
            checks = checks.replace('for(unsigned i=8;i<64;i++)if(sent[i]!=0)return 0;',
                                    'if(sent[8]!=ram[0x8036])return 0;'
                                    'for(unsigned i=9;i<64;i++)if(sent[i]!=0)return 0;')
            checks = checks.replace(' puts("PASS gain USB', r"""
 for(unsigned value=0;value<2;value++){
  init(&c);ram[0x8030]=20;ram[0x8035]=1;ram[0x8036]=value^1;
  eeprom[0x3f82]=0xc1;
  make_frame(frame,12);frame[6]=0x44;frame[16]=value;frame[17]=0;add_crc(frame+62,frame,62);
  unsigned dz=eeprom[0x3f80],gain=eeprom[0x3f81];
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||ram[0x8036]!=value||
     ram[0x8030]!=20||ram[0x8035]!=1||eeprom[0x3f83]!=(value?0xc1:0x80)||eeprom[0x3f80]!=dz||
     eeprom[0x3f81]!=gain||eeprom[0x3f82]!=0xc1||!get(&c,20)||
     !reboot(&c,20)||ram[0x8036]!=value||ram[0x8035]!=1||!get(&c,20))return 1;
 }
 puts("PASS saved analog/digital mode and independent reverse setting");
 puts("PASS gain USB""")
        if aliased_usb:
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);
 ram[0x8030]=13;ram[0x8031]=3;ram[0x8032]=2;ram[0x8033]=4;
 ram[0x8034]=1;ram[0x8035]=1;ram[0x8036]=1;ram[0x8037]=0x25;
 uint8_t state[8];memcpy(state,ram+0x8030,8);
 make_frame(frame,5);frame[6]=0x47;frame[16]=11;frame[17]=0;
 /* A valid CRC must not allow a reserved byte to be nonzero. */
 for(unsigned reserved=18;reserved<62;reserved++){
  frame[reserved]=1;add_crc(frame+62,frame,62);
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||
     memcmp(ram+0x8030,state,8))return 1;
  frame[reserved]=0;
 }
 add_crc(frame+62,frame,62);frame[62]^=1;
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||
    memcmp(ram+0x8030,state,8))return 1;
 add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||
    ram[0x8030]!=11||ram[0x8031]!=0||memcmp(ram+0x8032,state+2,6))return 1;
 frame[6]=0x52;frame[16]=0;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||ram[0x8030]!=11||
    ram[0x8032]!=2||ram[0x8035]!=0||ram[0x8036]!=1)return 1;
 frame[6]=0x44;frame[16]=0;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||ram[0x8030]!=11||
    ram[0x8032]!=2||ram[0x8035]!=0||ram[0x8036]!=0)return 1;
 puts("PASS USB buffer alias: settings and phase history preserved, 44 reserved positions and invalid CRC rejected");
 puts("PASS gain USB""")
        if dma_reset:
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);
 eeprom[0x3f80]=0x87; /* Odd parity: deadzone 7. */
 eeprom[0x3f81]=0x8a; /* Odd parity: gain 1.0. */
 eeprom[0x3f82]=0xc1;eeprom[0x3f83]=0xc1;
 c.mLowerData[0x5d]=7;
 make_frame(frame,7);frame[6]=0x44;frame[16]=0;frame[17]=0;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||
    ram[0x8030]!=10||ram[0x8032]!=255||ram[0x8035]!=1||ram[0x8036]!=0||
    c.mLowerData[0x5d]!=7||!get(&c,10)){fprintf(stderr,"DMA case 1: pc=%04x faults=%u bus=%u writes=%u gain=%u oldab=%u reverse=%u digital=%u dz=%u\n",c.mPC,faults,bus_faults,tag_writes,ram[0x8030],ram[0x8032],ram[0x8035],ram[0x8036],c.mLowerData[0x5d]);return 1;}
 frame[6]=0x47;frame[16]=13;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=2||
    ram[0x8030]!=13||ram[0x8035]!=1||ram[0x8036]!=0||!get(&c,13)){fprintf(stderr,"DMA case 2: pc=%04x faults=%u bus=%u writes=%u gain=%u oldab=%u reverse=%u digital=%u dz=%u\n",c.mPC,faults,bus_faults,tag_writes,ram[0x8030],ram[0x8032],ram[0x8035],ram[0x8036],c.mLowerData[0x5d]);return 1;}
 frame[6]=0x44;frame[16]=1;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=3||
    ram[0x8030]!=13||ram[0x8035]!=1||ram[0x8036]!=1||!get(&c,13)){fprintf(stderr,"DMA case 3: pc=%04x faults=%u bus=%u writes=%u gain=%u oldab=%u reverse=%u digital=%u dz=%u\n",c.mPC,faults,bus_faults,tag_writes,ram[0x8030],ram[0x8032],ram[0x8035],ram[0x8036],c.mLowerData[0x5d]);return 1;}
 frame[62]^=1;
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=3||
    ram[0x8030]!=13||ram[0x8035]!=1||ram[0x8036]!=1||!get(&c,13)){fprintf(stderr,"DMA case 4: pc=%04x faults=%u bus=%u writes=%u gain=%u oldab=%u reverse=%u digital=%u dz=%u\n",c.mPC,faults,bus_faults,tag_writes,ram[0x8030],ram[0x8032],ram[0x8035],ram[0x8036],c.mLowerData[0x5d]);return 1;}
 puts("PASS cleared live XDATA: EEPROM restores independent settings after valid and invalid SET");
 puts("PASS gain USB""")
        if dma_reset and not restore_rejected:
            checks = checks.replace('||ram[0x8030]!=20)return 1;', ')return 1;')
            checks = checks.replace(
                '||tag_writes!=3||\n    ram[0x8030]!=13||ram[0x8035]!=1||ram[0x8036]!=1||!get(&c,13)',
                '||tag_writes!=3||eeprom[0x3f81]!=0xcd||eeprom[0x3f82]!=0xc1||eeprom[0x3f83]!=0xc1',
            ).replace('after valid and invalid SET','after a valid SET, and invalid CRC leaves EEPROM intact')
        if scan_count:
            checks = checks.replace('for(unsigned i=9;i<64;i++)if(sent[i]!=0)return 0;',
                                    'if(sent[9]!=upper[0x94-0x80])return 0;'
                                    'for(unsigned i=10;i<64;i++)if(sent[i]!=0)return 0;')
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);ram[0x8030]=10;ram[0x8035]=0;ram[0x8036]=1;
 for(unsigned count=0;count<256;count++){
  upper[0x94-0x80]=(uint8_t)count;
  if(!get(&c,10)||upper[0x94-0x80]!=count)return 1;
 }
 puts("PASS USB read of all 256 scan counts, counter unchanged");
 puts("PASS gain USB""")
        if timing_readback:
            checks = checks.replace('for(unsigned i=9;i<64;i++)if(sent[i]!=0)return 0;',
                                    'if(memcmp(sent+9,ram+0x8053,2)||sent[11]!=ram[0x8050]||'
                                    'memcmp(sent+12,ram+0x8061,7))return 0;'
                                    'for(unsigned i=19;i<64;i++)if(sent[i]!=0)return 0;')
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);ram[0x8030]=10;ram[0x8035]=1;ram[0x8036]=1;
 for(unsigned milli=0;milli<=2000;milli++){
  ram[0x8053]=(uint8_t)milli;ram[0x8054]=(uint8_t)(milli>>8);
  ram[0x8050]=(uint8_t)milli;
  for(unsigned key=0;key<7;key++)ram[0x8061+key]=(uint8_t)(milli+key*30);
  if(!get(&c,10))return 1;
 }
 puts("PASS all fine gain values and eight timing settings in 64-byte USB readback");
 puts("PASS gain USB""")
        if timing_readback and packed_timing:
            mapping = {'8050': '8063', '8053': '8061', '8054': '8062', '8061': '8064'}
            checks = re.sub(r'8050|8053|8054|8061', lambda match: mapping[match[0]], checks)
        if connected_timing:
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);
 eeprom[0x3f81]=0x8a;
 ram[0x8030]=10;
 uint8_t prior[10], expected[10];
 for(unsigned field=0;field<=9;field++){
  for(unsigned value=0;value<4;value++){
   unsigned settings[]={0,255,2000,2001};unsigned raw=settings[value];
   make_frame(frame,12);frame[6]=0x54;frame[7]=(uint8_t)field;
   frame[16]=(uint8_t)raw;frame[17]=(uint8_t)(raw>>8);
   add_crc(frame+62,frame,62);
   memcpy(prior,ram+0x8061,10);memcpy(expected,prior,10);
   if(field==0&&raw<=2000){expected[0]=(uint8_t)raw;expected[1]=(uint8_t)(raw>>8);}
   if(field>=1&&field<=8&&raw<=255)expected[field+1]=(uint8_t)raw;
   if(!request(&c,0x21,9,64)||!out(&c,frame,1)||
      memcmp(ram+0x8061,expected,10)||tag_writes){
      fprintf(stderr,"T setting field=%u value=%u pc=%04x faults=%u\n",field,raw,c.mPC,faults);return 1;
   }
   if(field<9 && raw<=(field?255:2000) && !get(&c,10))return 1;
  }
 }
 puts("PASS full USB SET/GET, input range and selector rejection for all nine new settings");
 puts("PASS gain USB""")
        if ram_probe:
            checks = checks.replace('for(unsigned i=10;i<64;i++)if(sent[i]!=0)return 0;',
                                    'if(memcmp(sent+10,ram+0x8060,21)||memcmp(sent+31,ram+0x8080,28))return 0;'
                                    'for(unsigned i=59;i<64;i++)if(sent[i]!=0)return 0;')
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);ram[0x8030]=7;
 for(unsigned i=0;i<21;i++)ram[0x8060+i]=(uint8_t)(39*i+15);
 for(unsigned i=0;i<28;i++)ram[0x8080+i]=(uint8_t)(23*i+8);
 for(unsigned i=0;i<64;i++)if(!get(&c,7))return 1;
 puts("PASS read-only USB snapshots of all 49 candidate XDATA bytes");
 puts("PASS gain USB""")
        if page81:
            checks = re.sub(r'80(?=6[0-9a-f]|7[0-4])', '81', checks)
            source = source.replace('(address>=0x8010&&address<=0x8074)',
                                    '((address>=0x8010&&address<=0x8037)||(address>=0x8160&&address<=0x8174))')
        if ram_probe and ram_retention:
            checks = checks.replace('0x8060', '0x8160').replace('0x8080', '0x8180')
            checks = checks.replace(' puts("PASS gain USB', r"""
 init(&c);eeprom[0x3f81]=0x8a;
 for(unsigned seed=0;seed<=255;seed+=17){
  make_frame(frame,0);frame[6]=0x50;frame[7]=0xa5;frame[16]=seed;frame[17]=0;
  add_crc(frame+62,frame,62);
  if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||!get(&c,10))return 1;
  for(unsigned i=0x60;i<=0x74;i++)if(ram[0x8100+i]!=(seed^i))return 1;
  for(unsigned i=0x80;i<=0x9b;i++)if(ram[0x8100+i]!=(seed^i))return 1;
 }
 frame[7]=0;frame[16]=0;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||ram[0x8160]!=(255^0x60))return 1;
 frame[7]=0xa5;frame[17]=1;add_crc(frame+62,frame,62);
 if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes||ram[0x8160]!=(255^0x60))return 1;
 puts("PASS 16 diagnostic patterns over 49 XDATA bytes; no EEPROM writes; invalid frames leave RAM unchanged");
 puts("PASS gain USB""")
        fixture.write_text(source + checks)
        image.write_bytes(builder(work))
        subprocess.run(['gcc', '-O2', '-Iwork', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(image)], check=True)


if __name__ == '__main__':
    import sys
    verify(Path(sys.argv[1]).resolve())
