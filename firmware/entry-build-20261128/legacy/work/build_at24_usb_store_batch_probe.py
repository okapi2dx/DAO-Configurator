import binascii,hashlib,json,subprocess
from audit_updater_hex_envelope import ROOT,HEX,parse_hex
from build_at24c128_image import encode_hex

def emit_serial_primitives(e,l,c,b,*,absolute_low=False,read_only=False):
 l('address');c('start');e('74 a0');c('send');b('50','addressbad');e('74 3f');c('send');b('50','addressbad')
 e('e8' if absolute_low else 'e8 44 80');c('send');e('22')
 l('addressbad');e('c3 22')
 l('read');c('address');b('50','readbad');c('start');e('74 a1');c('send');b('50','readbad');c('receive');c('stop');e('ed d3 22')
 l('readbad');c('stop');e('c3 22')
 if not read_only:
  l('write');c('address');b('50','writebad');e('ed');c('send');b('50','writebad');c('stop');e('7c ff')
  l('poll');c('start');e('74 a0');c('send');c('stop');b('40','ready');b('dc','poll');e('79 e2 c3 22')
  l('ready');e('d3 22')
  l('writebad');c('stop');e('79 e1 c3 22')
 l('delay');e('7f 40');l('delayloop');e('00');b('df','delayloop');e('22')
 l('start');e('53 94 bf c2 b5 d2 b6 d2 b5');c('delay');e('c2 b6');c('delay');e('c2 b5 22')
 l('stop');e('53 94 bf c2 b6');c('delay');e('d2 b5');c('delay');e('d2 b6 22')
 l('send');e('fa 7b 08')
 l('sendloop');e('ea a2 e7 92 b6');c('delay');e('d2 b5');c('delay');e('c2 b5 ea 23 fa');b('db','sendloop')
 e('43 94 40');c('delay');e('d2 b5');c('delay');e('a2 b6 b3 c2 b5 53 94 bf 22')
 l('receive');e('43 94 40 7d 00 7b 08')
 l('recvloop');c('delay');e('d2 b5');c('delay');e('a2 b6 ed 33 fd c2 b5');b('db','recvloop')
 e('53 94 bf d2 b6');c('delay');e('d2 b5');c('delay');e('c2 b5 22')

def main():
 mem,_=parse_hex(HEX.read_text().splitlines());stock=bytes(mem.get(i,255) for i in range(65536));image=bytearray(stock[:16384])
 r=bytearray.fromhex('a5 02 01 00 00 00 74 01 03 07 23 0c e2 04');r+=binascii.crc_hqx(r[1:],0xffff).to_bytes(2,'little')
 code=bytearray();labels={};absrefs=[];rels=[]
 def e(h):code.extend(bytes.fromhex(h))
 def l(n):labels[n]=0x3a00+len(code)
 def j(n,op='02'):e(op);absrefs.append((len(code),n));e('00 00')
 def c(n):j(n,'12')
 def b(h,n):e(h);rels.append((len(code),n));e('00')
 def eq(d,v):e(f'e5 {d:02x} 64 {v:02x} 60 03');j('fallback')
 def check(n):b('40',n);j('ioerr');l(n)
 l('setup')
 for d,v in [(0x4c,0),(0x4d,3),(0x4e,0),(0x4f,0),(0x50,16),(0x51,0)]:eq(d,v)
 e('e5 4a b4 21 03');j('arm');eq(0x4a,0xa1);eq(0x4b,1)
 e('c0 a8 c2 af c0 94 ae 81 78 00')
 l('getloop');c('read');b('40','getok');j('geterror')
 l('getok');e('c0 e0 08');b('b8 10','getloop')
 # All EEPROM reads finish before touching the USB transmit FIFO.
 e('75 db 10 75 dd 00 90 ff dc ee 04 f8 79 10')
 l('getsend');e('e6 f0 08');b('d9','getsend')
 e('8e 81 d0 94 d0 a8 75 f9 10 02 36 c6')
 l('geterror');e('8e 81');c('stop');e('d0 94 d0 a8 02 37 5e')
 l('arm');eq(0x4b,9);e('d2 31 02 36 c6')
 l('fallback');e('e5 4a 60 03 02 1f c9 02 1f a3')
 l('out')
 # Only our still-armed SETUP may stream into reserved slot B.
 for d,v in [(0x4a,0x21),(0x4b,9),(0x4c,0),(0x4d,3),(0x4e,0),(0x4f,0),(0x50,16),(0x51,0)]:
  e(f'e5 {d:02x} 64 {v:02x} 60 03');j('stockout')
 b('20 31','outstart');j('stockout')
 l('outstart');e('c2 31 53 d2 fe c0 a8 c2 af c0 94 ae 81 75 db 00 75 dd 00 90 ff dc 78 10')
 # Temporary stack payload is owned only while EA=0; no persistent RAM.
 l('capture');e('e0 c0 e0');b('d8','capture')
 e('ee 04 f8 e6 64 a5');b('60','markerok');j('outfail')
 l('markerok');e('79 00')
 l('outloop');e('ee 04 29 f8 e6 fd e9');b('70','notmarker');e('7d 00')
 l('notmarker');e('e9 f8');c('write');b('40','writeok');j('outfail')
 l('writeok');e('e9 f8');c('read');b('40','readok');j('outfail')
 l('readok');e('fc ee 04 29 f8 e6 fd e9');b('70','compare');e('7d 00')
 l('compare');e('ed 6c');b('60','byteok');j('outfail')
 l('byteok');e('09');b('b9 10','outloop')
 e('78 00 7d a5');c('write');b('40','commitok');j('outfail')
 l('commitok');c('read');b('40','commitread');j('outfail')
 l('commitread');e('64 a5');b('60','outdone');j('outfail')
 l('outdone');c('stop');e('8e 81 d0 94 d0 a8 75 f9 00 02 36 c6')
 l('outfail');e('8e 81');c('stop');e('d0 94 d0 a8 02 37 5e')
 l('stockout');e('02 26 ad')
 emit_serial_primitives(e,l,c,b)
 for o,n in absrefs:code[o:o+2]=labels[n].to_bytes(2,'big')
 for o,n in rels:
  delta=labels[n]-(0x3a00+o+1);assert -128<=delta<=127,(n,delta);code[o]=delta&255
 assert 0x3a00+len(code)<0x3d00,len(code)
 report=stock[0x540:0x56e]+bytes.fromhex('06 00 ff 09 01 15 00 26 ff 00 75 08 95 10 b1 02 c0')
 patches={0x24c0:b'\x12'+labels['out'].to_bytes(2,'big'),0x3a00:bytes(code),0x1f9f:bytes.fromhex('02 3a 00'),0x3d00:report,0x3d80:bytes(r),0x452:bytes([63,0]),0x427+12:bytes.fromhex('07 96'),0x1948:bytes.fromhex('f5 46 75 47 3f 75 56 ff 75 57 3d 75 58 00')}
 for a,data in patches.items():
  if a>=0x3a00:assert all(i not in mem for i in range(a,a+len(data)))
  image[a:a+len(data)]=data
 assert image[0x3f40:]==stock[0x3f40:16384]
 qa=ROOT/'work/qa-at24-usb-store-batch';qa.mkdir(exist_ok=True)
 binary=qa/'probe.bin';binary.write_bytes(image+b'\xff'*(65536-16384))
 source=(ROOT/'work/simulate_stock_control.c').read_text().split('int main(int argc,char **argv)')[0]
 model=(ROOT/'work/stock_boot_i2c_model.inc').read_text().replace('if(bus_word!=0x3ffe)bus_fault(cpu,__LINE__);','if(bus_word<0x3f80 || bus_word>=0x3f90)bus_fault(cpu,__LINE__);')
 model=model.replace('bus_pending=0;}bus_mode=0;', 'bus_pending=0;busy_polls=busy_mode==2?1000:busy_mode==1?2:0;}bus_mode=0;')
 model=model.replace('unsigned p=cpu->mSFR[address-128],input=', 'if((readlimit==16 && readn>0 && readn<16) || (sentn>0 && sentn<16)){bus_fault(cpu,__LINE__);return;}unsigned p=cpu->mSFR[address-128],input=')
 model=model.replace('if(bus_ack)bit=0;', 'if(bus_ack){bit=0;if(bus_index==0 && (deny_address || busy_polls)){bit=1;if(busy_polls)busy_polls--;}if(bus_index==3 && deny_data){bit=1;deny_data=0;}}')
 source+='\nstatic uint8_t eeprom[16384];static unsigned wp,tag_writes,tag_reads,read_count,busy_polls,busy_mode,deny_address,deny_data;\n'+model
 source='struct em8051;static int tracked_tick(struct em8051 *);\n'+source.replace('tick(c)','tracked_tick(c)')
 source+='\nstatic unsigned maxsp;static int tracked_tick(struct em8051 *c){int r=tick(c);if(c->mSFR[REG_SP]>maxsp)maxsp=c->mSFR[REG_SP];return r;}\n'
 source+=(ROOT/'work/at24_usb_store_batch_verify.inc').read_text().replace('tick(c)','tracked_tick(c)')
 cfile=qa/'verify.c';cfile.write_text(source);exe=qa/'verify.exe'
 subprocess.run(['gcc','-O2','-Iwork/emu8051',str(cfile),'work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c','-o',str(exe)],cwd=ROOT,check=True)
 result=subprocess.run([str(exe),str(binary)],cwd=ROOT,capture_output=True,text=True);(qa/'cpu.log').write_text(result.stdout+result.stderr)
 if result.returncode:raise RuntimeError(result.stdout+result.stderr)
 print(result.stdout.strip());print('added code bytes',len(code))
 boot=(ROOT/'work/qa-usb-setup-trace/boot_verify.c').read_text().replace('sent[12]!=0x03 || sent[13]!=0x96','sent[12]!=0x07 || sent[13]!=0x96')
 boot_c=qa/'boot_verify.c';boot_c.write_text(boot);boot_exe=qa/'boot_verify.exe';stockfile=qa/'stock.bin';stockfile.write_bytes(stock)
 subprocess.run(['gcc','-O2','-Iwork','-Iwork/emu8051',str(boot_c),'work/stock_boot_live_bank.c','work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c','-o',str(boot_exe)],cwd=ROOT,check=True)
 br=subprocess.run([str(boot_exe),str(stockfile),str(binary)],cwd=ROOT,capture_output=True,text=True);(qa/'boot.log').write_text(br.stdout+br.stderr)
 if br.returncode:raise RuntimeError(br.stdout+br.stderr)
 print(br.stdout.strip())
 out=ROOT/'outputs/ss001-firmware/experimental-at24-usb-store-batch';out.mkdir(exist_ok=True)
 target=out/'EXPERIMENTAL_AT24_USB_STORE_9607.hex';target.write_text(encode_hex(bytes(image)),encoding='ascii')
 parsed,_=parse_hex(target.read_text().splitlines());assert bytes(parsed[i] for i in range(16384))==image
 (out/'MANIFEST.json').write_text(json.dumps({'classification':'EXPERIMENTAL_USB_OUT_EEPROM_STAGING','revision':'9607','hex_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),'record_hex':r.hex(),'eeprom_device':'A0/A1','reserved_bytes':'3F80..3F8F','cpu_result':result.stdout.strip(),'boot_result':br.stdout.strip(),'settings':{'reverse':True,'digital':True,'deadzoneCounts':7,'holdMs':35,'delayMs':12,'gainMilli':1250},'hardwareBringupApproved':False,'physical_save_verified':False,'trigger':'SET_REPORT16 writes slotB; GET_REPORT16 reads raw slotB; no runtime application','protection':'diagnostic slotB only; first incoming byteA5 required; invalidate marker, stream/readback, commit marker last; host validates fields/CRC and exact reply'},indent=2)+'\n')
 print(target)
if __name__=='__main__':main()
