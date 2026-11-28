from pathlib import Path
import subprocess,tempfile,sys
auto_reconnect = "--auto-reconnect" in sys.argv
extra_dense = False if "--no-extra-dense" in sys.argv else None
reuse_short_descriptor = "--reuse-short-descriptor" in sys.argv
from verify_usb_journal_integration import CHECKS
from build_controller_mode_9669 import build_controller_mode
work=Path(r'C:\Users\mroka\Documents\Codex\2026-11-04\ss001-v1-23\work')
source=(work/'qa-fixed64-eeprom-9645/verify.c').read_text().split('static void make_record(',1)[0]
source=('static unsigned model_corrupt_word,model_deny_after_read,model_cut_after_write;\n'+source.replace('bus_word>=0x3f90','bus_word>=0x3fa0'))
source=source.replace('bus_pending_value=bus_value;', 'bus_pending_value=bus_value^(bus_word==model_corrupt_word);')
source=source.replace('deny_address || busy_polls','deny_address || busy_polls || (model_deny_after_read && read_count==model_deny_after_read)')
source=source.replace('tick(c);if(c->mSFR[REG_SP]>max_sp)','tick(c);if(model_cut_after_write && tag_writes==model_cut_after_write && !bus_pending && bus_mode==0)return 0; if(c->mSFR[REG_SP]>max_sp)')
source=source.replace('(address>=0x8010&&address<=0x801f)','((address>=0x8010&&address<=0x8037)||(address>=0x8160&&address<=0x819b))')
source=source.replace('readlimit=64;memcpy(setup,frame,64);','readlimit=64;memcpy(setup,frame,64);memset(ram+0x8030,0,8);')
fixture=r"""
static uint8_t expected[10]={0xd0,7,15,0,0,0,0,0,0,0};
static int modes(struct em8051*c,unsigned saved,unsigned active,unsigned digital){
 if(!get(c,expected)||sent[19]!=saved||sent[20]!=active||sent[8]!=digital){
  fprintf(stderr,"mode wanted=%u/%u/%u got=%u/%u/%u ram=%u/%u eeprom=%02x\n",saved,active,digital,sent[19],sent[20],sent[8],ram[0x8190],ram[0x8191],eeprom[0x3f83]);return 0;
 }
 for(unsigned i=21;i<64;i++)if(sent[i])return 0;
 return 1;
}
static int descriptor_length(struct em8051*c,unsigned active,unsigned length){
 readn=sentn=faults=0;readlimit=8;
 uint8_t req[8]={0x80,6,0,1,0,0,18,0};req[6]=length;memcpy(setup,req,8);
 c->mSFR[0xd4-128]=4;
 if(!call(c,0x43)||sentn!=length){
  fprintf(stderr,"descriptor mode=%u request=%u upper6=%u len=%u\\n",active,length,upper[6],sentn);return 0;
 }
 if(length==2){
  if(sent[0]!=0x12||sent[1]!=0x01){
   fprintf(stderr,"short descriptor mode=%u bytes=%02x%02x\\n",active,sent[0],sent[1]);return 0;
  }
  return 1;
 }
 if(length!=18)return 0;
 uint8_t device[18]={0x12,0x01,0,1,0,0,0,0x40,
  active?0xcf:0xed,active?0x1c:0xfe,active?0x18:0,active?0x10:0,
  MODE_REVISION,0x96,0x01,0x02,0,0x01};
 if(memcmp(sent,device,sizeof device)){
  fprintf(stderr,"descriptor mode=%u actual=",active);
  for(unsigned i=0;i<18;i++)fprintf(stderr,"%02x",sent[i]);
  fprintf(stderr," expected=");
  for(unsigned i=0;i<18;i++)fprintf(stderr,"%02x",device[i]);
  fprintf(stderr,"\\n");return 0;
 }
 return 1;
}
static int descriptor(struct em8051*c,unsigned active){
 return descriptor_length(c,active,18)&&descriptor_length(c,active,2);
}
static int reconnect(struct em8051 *c, unsigned expected, int should_cycle){
 unsigned n, cycles=0, initialized=0, previous=0xffff, detached=0, attached=0;
 uint8_t sp=c->mSFR[REG_SP];
 c->mSFR[REG_IE]=0x80;
 c->mSFR[0xd9-128]=0xc0;
 unsigned hook=expected?0x241c:0x23f3;
 if(rom[0x241c]!=0x12 || rom[0x23f3]!=0x12 || memcmp(rom+0x241c,rom+0x23f3,3))return 0;
 c->mPC=(rom[hook+1]<<8)|rom[hook+2];c->mTickDelay=0;
 for(n=0;n<15000000 && c->mPC!=0x1542 && !faults;n++){
  if(c->mPC==0x34ab && previous!=0x34ab)cycles++;
  if(c->mPC==0x3555 && previous!=0x3555)initialized++;
  previous=c->mPC;tick(c);
  if(!(c->mSFR[0xd9-128]&0x40))detached=1;
  if(detached && (c->mSFR[0xd9-128]&0x40) && ram[0x8191]==expected)attached=1;
 }
 if(c->mPC!=0x1542 || faults || ram[0x8191]!=expected || cycles!=should_cycle || initialized!=should_cycle || detached!=should_cycle || attached!=should_cycle || c->mSFR[REG_SP]!=sp || c->mSFR[REG_IE]!=0x80){
  fprintf(stderr,"reconnect pc=%04x steps=%u cycles=%u init=%u active=%u faults=%u sp=%02x\n",c->mPC,n,cycles,initialized,ram[0x8191],faults,c->mSFR[REG_SP]);return 0;
 }
 return 1;
}
#define CHECK(x) do{if(!(x)){fprintf(stderr,"failed line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(int argc,char**argv){
 FILE*f=fopen(argv[1],"rb");struct em8051 c;
 if(!f||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;fclose(f);
 memset(eeprom,255,sizeof eeprom);
 CHECK(reboot(&c));CHECK(modes(&c,0,0,0));CHECK(descriptor(&c,0));
#if MODE_REVISION == 0x6a
 CHECK(reconnect(&c,0,0));
#endif
 CHECK(set(&c,0x54,1,77,1));expected[2]=77;
 uint8_t journal[28];memcpy(journal,eeprom+0x3f84,28);
 CHECK(set(&c,0x4d,0,1,1));CHECK(modes(&c,1,0,0));CHECK(descriptor(&c,0));
#if MODE_REVISION == 0x6a
 CHECK(reconnect(&c,1,1));CHECK(modes(&c,1,1,0));CHECK(descriptor(&c,1));
 CHECK(reconnect(&c,1,0));CHECK(set(&c,0x4d,0,1,1));CHECK(reconnect(&c,1,0));
 CHECK(set(&c,0x44,0,1,1));CHECK(modes(&c,1,1,1));
#else
 CHECK(set(&c,0x44,0,1,1));CHECK(modes(&c,1,0,1));
#endif
 CHECK(reboot(&c));CHECK(modes(&c,1,1,1));CHECK(descriptor(&c,1));
 CHECK(set(&c,0x44,0,0,1));CHECK(modes(&c,1,1,0));
 CHECK(reboot(&c));CHECK(modes(&c,1,1,0));
 CHECK(set(&c,0x4d,1,0,0));CHECK(set(&c,0x4d,0,2,0));CHECK(set(&c,0x4d,0,256,0));CHECK(modes(&c,1,1,0));
 CHECK(reboot(&c));CHECK(modes(&c,1,1,0));CHECK(set(&c,0x4d,0,0,1));CHECK(modes(&c,0,1,0));CHECK(descriptor(&c,1));
#if MODE_REVISION == 0x6a
 CHECK(reconnect(&c,0,1));CHECK(modes(&c,0,0,0));CHECK(descriptor(&c,0));CHECK(reconnect(&c,0,0));
#endif
 CHECK(reboot(&c));CHECK(modes(&c,0,0,0));CHECK(descriptor(&c,0));
 CHECK(!memcmp(journal,eeprom+0x3f84,28));
 uint8_t valid=eeprom[0x3f83];
 model_corrupt_word=0x3f83;
 CHECK(set(&c,0x4d,0,1,0));CHECK(modes(&c,0,0,0));
#if MODE_REVISION == 0x6a
 CHECK(reconnect(&c,0,0));CHECK(descriptor(&c,0));
#endif
 model_corrupt_word=0;
 eeprom[0x3f83]=valid;
 CHECK(reboot(&c));CHECK(modes(&c,0,0,0));
 eeprom[0x3f83]=0xff;
 CHECK(reboot(&c));CHECK(modes(&c,0,0,0));
 CHECK(!memcmp(journal,eeprom+0x3f84,28));
#if MODE_REVISION == 0x6a
 puts("PASS: both main-loop USB reinitializations, same-mode no-op and EEPROM failure no-op (CPU/SFR simulation)");
#endif
 puts("PASS: Default/Entry SET, saved and active readback, EEPROM persistence, USB device IDs, invalid fields and values, digital coexistence, rejected EEPROM write, erased legacy flag, timing journal preservation");
 return 0;
}
"""
with tempfile.TemporaryDirectory() as directory:
 root=Path(directory); c=root/'verify.c'; binary=root/'image.bin'; exe=root/'verify.exe'
 c.write_text(f'#define MODE_REVISION {0x6a if auto_reconnect else 0x69}\n#define PHYSICAL_ROM 1\n'+source+CHECKS.split('int main(',1)[0]+fixture)
 binary.write_bytes(build_controller_mode(
  work, auto_reconnect=auto_reconnect, compact="--compact" in sys.argv,
  extra_dense=extra_dense, reuse_short_descriptor=reuse_short_descriptor))
 subprocess.run(['gcc','-O2','-Iwork/emu8051',str(c),'work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c','-o',str(exe)],cwd=work.parent,check=True)
 subprocess.run([str(exe),str(binary)],check=True)


