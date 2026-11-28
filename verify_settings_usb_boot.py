"""Run stock reset, EEPROM code copy, settings restore and USB descriptors."""

import argparse
from pathlib import Path
import subprocess
import tempfile

from verify_oem_integration import load_hex

ROOT = Path(__file__).resolve().parent


def verify_usb_boot(work: Path, candidate: Path, revision: int) -> None:
    fixture = (work / 'qa-fixed64-eeprom-9645/boot_verify.c').read_text()
    fixture = fixture.replace('sent[12]!=0x45', f'sent[12]!=0x{revision:02x}')
    fixture = fixture.replace(
        'c.xread=rd;c.xwrite=wr;\n  for(n=0;n<20000 && c.mPC!=0x237e;n++)tick(&c);\n'
        '  if(c.mPC!=0x237e || c.mSFR[REG_SP]!=0xac)return 1;',
        '''c.xread=rd;c.xwrite=wr;
  for(n=0;n<2000000 && c.mPC!=0x2384 && !faults;n++)tick(&c);
  if(c.mPC!=0x2384 || c.mSFR[REG_SP]!=0xac || faults ||
     c.mLowerData[0x5d]!=(seed?7:0) || ram[0x8030]!=(seed?10:20) ||
     ram[0x8035]!=(seed?1:0) || ram[0x8036]!=(seed?1:0)){
   fprintf(stderr,"boot seed=%u pc=%04x sp=%02x gain=%u deadzone=%u reverse=%u digital=%u\\n",
       seed,c.mPC,c.mSFR[REG_SP],ram[0x8030],c.mLowerData[0x5d],ram[0x8035],ram[0x8036]);return 1;
  }''',
    )
    fixture = fixture.replace('ee[0x3ffe]=tag?255:97;',
                              '''ee[0x3ffe]=tag?255:97;
  if(seed){ee[0x3f80]=0xc7;ee[0x3f81]=0x8a;ee[0x3f82]=0xc1;ee[0x3f83]=0xc1;}''')
    fixture = fixture.replace(
        'puts("PASS: 6 stock GPIO/reset/AF-bank/return -> added-code GET_DESCRIPTOR cases")',
        'puts("PASS: six cold boots through EEPROM settings restore and USB GET_DESCRIPTOR")',
    )
    if revision in (0x67, 0x68):
        from fine_timing_record import TimingSettings, encode
        a = encode(TimingSettings(1234, 45, (1, 2, 3, 4, 5, 6, 7)), 255)
        b = encode(TimingSettings(987, 89, (7, 6, 5, 4, 3, 2, 1)), 0)
        cbytes = lambda data: ','.join(str(value) for value in data)
        fixture = fixture.replace('  if(stock_boot_live_bank', f"""
  const uint8_t a[14]={{{cbytes(a)}}}, b[14]={{{cbytes(b)}}};
  const uint8_t defaults[10]={{208,7,15,0,0,0,0,0,0,0}};
  memset(ee+0x3f84,255,28);
  if(seed)memcpy(ee+0x3f84,a,14);
  if(seed==2)memcpy(ee+0x3f92,b,14);
  const uint8_t *expected=seed==2?b+2:seed==1?a+2:defaults;
  if(stock_boot_live_bank""")
        fixture = fixture.replace('  readn=sentn=faults=hook_hits=0;readlimit=8;', r"""
  if(memcmp(ram+0x8161,expected,10)){
   fprintf(stderr,"cold boot fine settings mismatch seed=%u\n",seed);return 1;
  }
  readn=sentn=faults=hook_hits=0;readlimit=8;""")
        fixture = fixture.replace('sent[13]!=0x96)return 1;', r"""sent[13]!=0x96)return 1;
  readn=sentn=faults=0;readlimit=8;
  setup[0]=0xa1;setup[1]=1;setup[2]=0;setup[3]=3;
  setup[4]=setup[5]=0;setup[6]=64;setup[7]=0;c.mSFR[0xd4-128]=4;
  if(!call(&c,0x0043) || readn!=8 || sentn!=64 || memcmp(sent,"DZP1",4)
     || memcmp(sent+9,expected,10)){
   fprintf(stderr,"cold boot GET Feature seed=%u bytes=%u\n",seed,sentn);return 1;
  }""")
        fixture = fixture.replace('six cold boots through EEPROM settings restore and USB GET_DESCRIPTOR',
                                  'six cold boots: empty, single record, wraparound records, GET_DESCRIPTOR and GET Feature')
    if revision == 0x68:
        fixture = fixture.replace('0x8035', '0x818e').replace('0x8036', '0x818f')
    with tempfile.TemporaryDirectory() as temporary:
        directory = Path(temporary)
        source, stock, image, exe = (directory / name for name in ('boot.c', 'stock.bin', 'image.bin', 'boot.exe'))
        source.write_text(fixture)
        stock_map = load_hex(ROOT / 'SS001_v1.23_stock.hex')
        stock.write_bytes(bytes(stock_map.get(address, 255) for address in range(65536)))
        candidate_map = load_hex(candidate)
        image.write_bytes(bytes(candidate_map.get(address, 255) for address in range(16384)))
        subprocess.run(['gcc', '-O2', '-Iwork', '-Iwork/emu8051', str(source),
                        'work/stock_boot_live_bank.c', 'work/emu8051/core.c',
                        'work/emu8051/opcodes.c', 'work/emu8051/disasm.c', '-o', str(exe)],
                       cwd=work.parent, check=True)
        subprocess.run([str(exe), str(stock), str(image)], check=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('revision', type=lambda value: int(value, 16))
    args = parser.parse_args()
    verify_usb_boot(args.legacy_work.resolve(), args.candidate, args.revision)

