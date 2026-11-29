"""Exercise the actual REV9656 phase decoder and OEM HID report code."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_quadrature_probe import build_quadrature_probe
from verify_persistent_gain import verify


CHECKS = r"""
static const int phase_delta[4][4] = {
 {0,-1,1,0},{1,0,0,-1},{-1,0,0,1},{0,1,-1,0}
};

static int sample(struct em8051 *c, unsigned phase, unsigned overflow){
 uint8_t old_sfr[128], old_registers[32];
 c->sfrread[0xb0-0x80]=0;
 c->mSFR[0xb0-0x80]=(uint8_t)(0xe7|((phase&2)<<2)|((phase&1)<<4));
 c->mSFR[0xc8-0x80]=(uint8_t)(overflow?0x80:0);
 memcpy(old_sfr,c->mSFR,sizeof old_sfr);
 memcpy(old_registers,c->mLowerData,sizeof old_registers);
 c->mPC=0x23a7;c->mTickDelay=0;
 unsigned target=overflow?0x23de:0x23aa;
 for(unsigned n=0;n<500 && c->mPC!=target && !faults;n++)tick(c);
 if(c->mPC!=target || memcmp(old_registers,c->mLowerData,sizeof old_registers) ||
    c->mSFR[REG_SP]!=old_sfr[REG_SP] || c->mSFR[REG_PSW]!=old_sfr[REG_PSW] ||
    c->mSFR[REG_IE]!=old_sfr[REG_IE] || c->mSFR[REG_ACC]!=old_sfr[REG_ACC] ||
    c->mSFR[REG_B]!=old_sfr[REG_B] || c->mSFR[REG_DPL]!=old_sfr[REG_DPL] ||
    c->mSFR[REG_DPH]!=old_sfr[REG_DPH]){
    fprintf(stderr,"context target %04x pc %04x registers %d A %02x/%02x PSW %02x/%02x SP %02x/%02x IE %02x/%02x B %02x/%02x DPTR %02x%02x/%02x%02x\n",
        target,c->mPC,memcmp(old_registers,c->mLowerData,sizeof old_registers),old_sfr[REG_ACC],c->mSFR[REG_ACC],
        old_sfr[REG_PSW],c->mSFR[REG_PSW],old_sfr[REG_SP],c->mSFR[REG_SP],old_sfr[REG_IE],c->mSFR[REG_IE],
        old_sfr[REG_B],c->mSFR[REG_B],old_sfr[REG_DPH],old_sfr[REG_DPL],c->mSFR[REG_DPH],c->mSFR[REG_DPL]);
 }
 return c->mPC==target && !faults &&
    !memcmp(old_registers,c->mLowerData,sizeof old_registers) &&
    c->mSFR[REG_SP]==old_sfr[REG_SP] && c->mSFR[REG_PSW]==old_sfr[REG_PSW] &&
    c->mSFR[REG_IE]==old_sfr[REG_IE] && c->mSFR[REG_ACC]==old_sfr[REG_ACC] &&
    c->mSFR[REG_B]==old_sfr[REG_B] && c->mSFR[REG_DPL]==old_sfr[REG_DPL] &&
    c->mSFR[REG_DPH]==old_sfr[REG_DPH];
}
static void movement_init(struct em8051 *c,unsigned gain,unsigned deadzone,unsigned axis){
 init(c);
 c->mSFR[REG_ACC]=0xa5;c->mSFR[REG_PSW]=0x80;
 c->mSFR[REG_DPL]=0x34;c->mSFR[REG_DPH]=0x12;
 c->mSFR[REG_B]=0x5a;
 c->mLowerData[0x28]&=~0x10;
 c->mLowerData[0x5d]=deadzone;
 for(unsigned i=0;i<32;i++)c->mLowerData[i]=i*7;
 ram[0x8030]=gain;ram[0x8031]=0;ram[0x8032]=255;ram[0x8033]=0;ram[0x8034]=0;ram[0x8035]=0;ram[0x8036]=0;ram[0x8037]=0;
 upper[0x8b-0x80]=axis;
}
static int axis_report(struct em8051 *c,unsigned axis){
 sentn=0;
 return call(c,0x360e)&&sentn==5&&sent[0]==axis;
}
static int levels(struct em8051 *c,unsigned phase,unsigned expected){
 return sample(c,phase,0) && upper[0x8b-0x80]==expected;
}
int main(int argc,char **argv){
 FILE *f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 for(unsigned axis=0;axis<256;axis++)for(unsigned from=0;from<4;from++)for(unsigned to=0;to<4;to++){
  movement_init(&c,10,0,axis);
  unsigned expected=(axis+phase_delta[from][to])&255;
  if(!levels(&c,from,axis)||!levels(&c,from,axis)||!sample(&c,to,1)||
     !levels(&c,to,expected)||!axis_report(&c,expected)){
   fprintf(stderr,"axis=%u from=%u to=%u expected=%u got=%u pc=%04x faults=%u\n",axis,from,to,expected,upper[11],c.mPC,faults);
   return 1;
  }
 }
 for(unsigned phase=0;phase<2;phase++){
  movement_init(&c,10,0,127);
  if(!levels(&c,phase+2,127)||!levels(&c,phase,phase?128:126))return 1;
  c.mLowerData[0x21]|=1;  /* Arm the OEM physical falling-edge handler. */
  if(!call(&c,0x0013)||!axis_report(&c,phase?128:126)) {
   fprintf(stderr,"OEM falling-edge ISR duplicated movement, phase=%u\n",phase);return 1;
  }
 }
 movement_init(&c,10,0,127);
 if(!levels(&c,0,127))return 1;
 c.mLowerData[0x26]|=2;  /* SET_REPORT armed. */
 if(!levels(&c,2,127)||ram[0x8032]!=0)return 1;
 c.mLowerData[0x26]&=~2u;
 if(!levels(&c,2,128))return 1;
 const unsigned cycle[]={0,2,3,1};
 for(unsigned gain=0;gain<=20;gain++)for(unsigned direction=0;direction<2;direction++){
  movement_init(&c,gain,0,127);
  if(!levels(&c,0,127))return 1;
  for(unsigned i=1;i<=200;i++){
   int delta=(i*gain)/10;
   unsigned expected=(127+(direction?-delta:delta))&255;
   if(!levels(&c,cycle[(direction?0-i:i)&3],expected)){
    fprintf(stderr,"fractional gain=%u direction=%u step=%u expected=%u got=%u\n",gain,direction,i,expected,upper[11]);return 1;
   }
  }
 }
 for(unsigned deadzone=1;deadzone<=50;deadzone++){
  movement_init(&c,10,deadzone,127);
  if(!levels(&c,0,127))return 1;
  for(unsigned i=1;i<=deadzone+3;i++){
   if(!levels(&c,cycle[i&3],127+(i>deadzone?i-deadzone:0)))return 1;
  }
  for(unsigned i=1;i<=deadzone+3;i++){
   if(!levels(&c,cycle[(deadzone+3-i)&3],130-(i>deadzone?i-deadzone:0)))return 1;
  }
  if(!call(&c,0x3a24) || ram[0x8033] || ram[0x8034])return 1;
 }
 puts("PASS 4096 phase/axis/wrap cases, 8400 gain steps, 50 deadzones, no double count in INT1, real firmware HID byte");
 return 0;
}
"""


def verify_quadrature(work: Path, builder=build_quadrature_probe, reverse: bool = False, digital: bool = False) -> None:
    code = (work / 'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(', 1)[0]
    code = code.replace('(address>=0x8010&&address<=0x801f)', '(address>=0x8010&&address<=0x8037)')
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        fixture, image, exe = (directory / name for name in ('check.c', 'image.bin', 'check.exe'))
        checks = CHECKS
        if reverse:
            checks = checks.replace(' const unsigned cycle[]', """
 for(unsigned from=0;from<4;from++)for(unsigned to=0;to<4;to++){
  movement_init(&c,10,0,127);ram[0x8035]=1;
  if(!levels(&c,from,127)||!levels(&c,to,127-phase_delta[from][to])||
     !axis_report(&c,127-phase_delta[from][to]))return 1;
 }
 puts("PASS reversed phase pairs and USB output");
 const unsigned cycle[]""")
        if digital:
            checks = checks.replace(' const unsigned cycle[]', """
 for(unsigned reverse=0;reverse<2;reverse++)for(unsigned from=0;from<4;from++)for(unsigned to=0;to<4;to++){
  movement_init(&c,10,0,51);ram[0x8035]=reverse;ram[0x8036]=1;
  upper[0x92-0x80]=0xa7;upper[0x93-0x80]=0xf5;
  int delta=phase_delta[from][to]*(reverse?-1:1);
  unsigned bits=delta>0?0x10:delta<0?0x20:0;
  if(!levels(&c,from,51)||!levels(&c,to,51)||!axis_report(&c,127)||
     sent[1]!=0||sent[2]!=0xa7||sent[3]!=(0xc5|bits)||sent[4]!=0)return 1;
  for(unsigned tick=0;tick<14;tick++){
   if(!call(&c,0x3be8)||!axis_report(&c,127)||sent[3]!=(0xc5|bits))return 1;
  }
  if(!call(&c,0x3be8)||!axis_report(&c,127)||sent[3]!=0xc5||ram[0x8037])return 1;
  ram[0x8036]=0;
  if(!axis_report(&c,51)||sent[3]!=0xf5)return 1;
 }
 puts("PASS B13/B14 directions, reverse combinations, hold and release, five-byte HID");
 const unsigned cycle[]""")
        fixture.write_text(code + checks)
        image.write_bytes(builder(work))
        subprocess.run(['gcc', '-O2', '-Iwork/emu8051', str(fixture),
                        'work/emu8051/core.c', 'work/emu8051/opcodes.c',
                        'work/emu8051/disasm.c', '-o', str(exe)], cwd=work.parent, check=True)
        subprocess.run([str(exe), str(image)], check=True)
    verify(work, builder=builder, phase=True, reverse=reverse, digital=digital)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    verify_quadrature(parser.parse_args().legacy_work.resolve())

