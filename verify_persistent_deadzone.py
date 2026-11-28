"""Exercise the REV9652 CPU image with the prior GPIO EEPROM model."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from build_persistent_deadzone_probe import build_persistent_probe


CHECKS = r"""
static int boot(struct em8051 *c,unsigned expected) {
    init(c);readn=sentn=faults=0;readlimit=8;
    c->xwrite=wr; /* Allow the normal OEM init to initialize XRAM. */
    c->mLowerData[0x5d]=0xa5;c->mPC=0x2381;c->mTickDelay=0;
    for(unsigned i=0;i<250000&&c->mPC!=0x2384&&!faults&&!bus_faults;i++)tick(c);
    if(c->mPC!=0x2384||faults||bus_faults||tag_writes||c->mLowerData[0x5d]!=expected ||
        c->mSFR[REG_SP]!=0xac||c->mSFR[REG_IE]!=0x80||c->mSFR[0x94-128]!=0x12){
        fprintf(stderr,"boot byte %02x expected %u got %u pc=%04x faults=%u/%u\n",
                eeprom[0x3f80],expected,c->mLowerData[0x5d],c->mPC,faults,bus_faults);
        return 0;
    }
    c->xwrite=xwrite;
    c->mLowerData[0x26]&=~4u; /* Apply the stock normal-mode selection at 0x2391. */
    return 1;
}
static unsigned parity(unsigned v){
    unsigned odd=0;
    for(;v;v>>=1)odd^=v&1;
    return odd;
}
static int get(struct em8051*c,unsigned t){
    return request(c,0xa1,1,64)&&sentn==64&&!memcmp(sent,"DZP1",4)&&sent[4]==t;
}
int main(int argc,char**argv){
    FILE*f;struct em8051 c;uint8_t frame[64];
    if(argc!=2||!(f=fopen(argv[1],"rb"))||fread(rom,1,sizeof rom,f)!=sizeof rom)return 2;
    fclose(f);memset(eeprom,255,sizeof eeprom);
    for(unsigned byte=0;byte<256;byte++){
        eeprom[0x3f80]=byte;
        unsigned threshold=byte&63;
        if(!boot(&c,(byte&128)&&parity(byte)&&threshold<=50?threshold:0))return 3;
    }
    for(unsigned t=0;t<=50;t++){
        init(&c);make_frame(frame,t);c.mLowerData[0x5d]=255;c.mLowerData[0x6a]=6;c.mLowerData[0x6d]=1;
        if(!request(&c,0x21,9,64)||!out(&c,frame,1)||tag_writes!=1||
            (eeprom[0x3f80]&63)!=t||!parity(eeprom[0x3f80])||
            !get(&c,t)||c.mLowerData[0x6a]||c.mLowerData[0x6d]||!boot(&c,t)||!get(&c,t)){
              fprintf(stderr,"save %u byte=%02x writes=%u value=%u spmax=%u\n",
                      t,eeprom[0x3f80],tag_writes,c.mLowerData[0x5d],max_sp);
              return 4;
        }
    }
    for(unsigned scenario=0;scenario<4;scenario++){
        init(&c);make_frame(frame,12);c.mLowerData[0x5d]=50;
        if(scenario==0)wp=0;
        if(scenario==1)deny_address=1;
        if(scenario==2)frame[62]^=1;
        if(scenario==3)deny_word=0x3f80;
        unsigned prior=eeprom[0x3f80];
        if(!request(&c,0x21,9,64)||!out(&c,frame,1)||
           (scenario!=3 && eeprom[0x3f80]!=prior) ||
           c.mLowerData[0x5d]!=50||!get(&c,50)) {
            fprintf(stderr,"failed rejection scenario %u, byte %02x -> %02x\n",
                    scenario,prior,eeprom[0x3f80]);
            return 5;
        }
    }
    for(unsigned i=0;i<sizeof eeprom;i++)if(i!=0x3f80 && eeprom[i]!=255)return 6;
    printf("PASS 51 SET/GET/reboot settings, 256 startup bytes, four rejected updates, single EEPROM address; max SP=%02X\n",max_sp);
    return 0;
}
"""


def verify(work: Path) -> None:
    fixture = (work / "qa-fixed64-eeprom-9645/verify.c").read_text()
    anchor = "static void make_record("
    if fixture.count(anchor) != 1:
        raise ValueError("unexpected EEPROM test fixture")
    with tempfile.TemporaryDirectory() as folder:
        directory = Path(folder)
        source, image, binary = (directory / name for name in ("checks.c", "rom.bin", "verify.exe"))
        source.write_text(fixture.split(anchor, 1)[0] + CHECKS)
        image.write_bytes(build_persistent_probe(work))
        subprocess.run(["gcc", "-O2", "-Iwork", "-Iwork/emu8051", str(source),
                        "work/emu8051/core.c", "work/emu8051/opcodes.c",
                        "work/emu8051/disasm.c", "-o", str(binary)], cwd=work.parent, check=True)
        subprocess.run([str(binary), str(image)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("legacy_work", type=Path)
    verify(parser.parse_args().legacy_work.resolve())
