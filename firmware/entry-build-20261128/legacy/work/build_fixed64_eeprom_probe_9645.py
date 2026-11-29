"""Build a fixed64-to-slot-B diagnostic on the stock USB and AT24 paths."""
import hashlib
import json
import shutil
import zipfile

import build_usb_receive_probe_9639 as transport
from audit_updater_hex_envelope import ROOT, HEX, parse_hex
from build_at24_usb_store_batch_probe import emit_serial_primitives
from build_at24c128_image import encode_hex

WORK=ROOT/'work'
QA=WORK/'qa-fixed64-eeprom-9645'
OUT=ROOT/'outputs/ss001-firmware/experimental-fixed64-eeprom-9645'
TARGET='EXPERIMENTAL_FIXED64_EEPROM_9645.hex'


def make_collector():
    original=(WORK/'COLLECT_USB_RECEIVE_9639.ps1').read_text()
    header=original[original.index('Add-Type -TypeDefinition'):original.index(' public static bool Valid(')]
    header=header.replace('Ss001Receive39','Ss001Store45').replace('0x9639','0x9645')
    methods=r'''
 public static int Crc(byte[] bytes,int start,int count){
  int crc=65535;
  for(int i=start;i<start+count;i++){
   crc^=bytes[i]<<8;
   for(int bit=0;bit<8;bit++)crc=((crc<<1)^((crc&32768)!=0?0x1021:0))&65535;
  }
  return crc;
 }
 public static byte[] Body(uint sequence){
  var bytes=new byte[64];
  byte[] header={0x53,0x36,0x43,0x31,1,1};
  byte[] settings={0x74,1,3,7,35,12,0xe2,4};
  Array.Copy(header,bytes,6);
  Array.Copy(BitConverter.GetBytes(sequence),0,bytes,6,4);
  Array.Copy(settings,0,bytes,10,8);
  int crc=Crc(bytes,0,62);bytes[62]=(byte)crc;bytes[63]=(byte)(crc>>8);
  return bytes;
 }
 public static byte[] Expected(byte[] body){
  var record=new byte[16];record[0]=0xa5;record[1]=2;
  Array.Copy(body,6,record,2,12);
  int crc=Crc(record,1,13);record[14]=(byte)crc;record[15]=(byte)(crc>>8);
  return record;
 }
 public static string Record(byte[] reply){
  if(reply==null || reply.Length!=65 || reply[0]!=0 || reply[64]!=0xa5)throw new Exception("Invalid reply length/ID");
  byte[] id={0x53,0x56,0x34,0x35,1};
  for(int i=0;i<id.Length;i++)if(reply[1+i]!=id[i])throw new Exception("Invalid reply identity");
  for(int i=22;i<64;i++)if(reply[i]!=0)throw new Exception("Invalid reply padding");
  return BitConverter.ToString(reply,6,16);
 }
 public static byte[] Read(SafeFileHandle h){
  if(!Qualified(h))throw new Exception("Not REV9645; no GET sent");
  var reply=new byte[65];
  if(!HidD_GetFeature(h,reply,65))throw new Exception("GetFeature failed: "+Marshal.GetLastWin32Error());
  return reply;
 }
 public static void Send(SafeFileHandle h,byte[] body){
  if(!Qualified(h))throw new Exception("Not REV9645; no SET sent");
  if(body==null||body.Length!=64)throw new Exception("Invalid outgoing length");
  var wire=new byte[65];Array.Copy(body,0,wire,1,64);
  if(!HidD_SetFeature(h,wire,65))throw new Exception("SetFeature failed: "+Marshal.GetLastWin32Error());
 }
 public static void Test(){
  byte[] body=Body(1);byte[] record=Expected(body);
  if(BitConverter.ToString(record)!="A5-02-01-00-00-00-74-01-03-07-23-0C-E2-04-2C-E0")
   throw new Exception("Format-2 golden mismatch");
  if((body[62]|body[63]<<8)!=Crc(body,0,62) || body[0]!=0x53 || body[61]!=0)
   throw new Exception("Invalid SET body");
  var reply=new byte[65];byte[] id={0x53,0x56,0x34,0x35,1};Array.Copy(id,0,reply,1,5);
  Array.Copy(record,0,reply,6,16);reply[64]=0xa5;
  if(Record(reply)!=BitConverter.ToString(record))throw new Exception("Valid reply rejected");
  foreach(int i in new int[]{0,1,2,3,4,5,22,63,64}){
   var bad=(byte[])reply.Clone();bad[i]^=1;
   bool rejected=false;try{Record(bad);}catch{rejected=true;}
   if(!rejected)throw new Exception("Invalid frame accepted");
  }
 }
}
"@
'''
    source=(WORK/'fixed64_eeprom_collector_9645.ps1').read_text()
    assert source.count('# __WINHID__')==1
    return source.replace('# __WINHID__',header+methods)


def build():
    stock,_,usb,_=transport.build()
    code=bytearray()
    labels,absolute,relative={},{},{}
    start=0x3800
    def e(value):code.extend(bytes.fromhex(value))
    def l(name):labels[name]=start+len(code)
    def opcode_ref(op,name,refs,placeholder):
        e(op);refs[len(code)]=name;e(placeholder)
    def j(name):opcode_ref('02',name,absolute,'00 00')
    def c(name):opcode_ref('12',name,absolute,'00 00')
    def b(op,name):opcode_ref(op,name,relative,'00')
    def eq(reg,value,fail):
        e(f'e5 {reg:02x} 64 {value:02x} 60 03');j(fail)
    def expect(value):
        e(f'e0 64 {value:02x} 60 03');j('out_fail');e('a3')
    def require_carry():
        e('40 03');j('io_fail')
    fields=[(0x4c,0),(0x4d,3),(0x4e,0),(0x4f,0),(0x50,64),(0x51,0)]
    l('setup')
    e('30 32 03');j('fallback')
    for register,value in fields:eq(register,value,'fallback')
    eq(0xaf,0x80,'fallback')
    e('e5 4a b4 21 03');j('arm')
    eq(0x4a,0xa1,'fallback');eq(0x4b,1,'fallback')
    # Read all 16 bytes before touching the transmit FIFO.
    e('c0 a8 c2 af c0 94 78 00 90 80 10')
    l('get_read');c('read');require_carry();e('f0 a3 08');b('b8 10','get_read')
    e('75 db 10 75 dd 00 90 ff dc')
    for value in b'SV45\x01':e(f'74 {value:02x} f0')
    e('7e 10')
    l('get_fifo');e('90 80 00 8e 82 e0 90 ff dc f0 0e');b('be 20','get_fifo')
    e('7e 2a e4')
    l('get_zero');e('f0');b('de','get_zero')
    e('74 a5 f0 75 46 00 75 47 00 75 f9 40 d0 94 d0 a8 02 36 c6')
    l('arm');eq(0x4b,9,'fallback');e('d2 31 02 36 c6')
    l('fallback');e('e5 4a 60 03 02 1f c9 02 1f a3')

    l('out')
    e('30 32 03');j('stock_out')
    for register,value in [(0x4a,0x21),(0x4b,9),*fields]:eq(register,value,'stock_out')
    e('20 31 03');j('stock_out')
    e('c2 31 c0 a8 c2 af c0 94')
    eq(0xaf,0x80,'out_fail')
    e('e5 d2 20 e0 03');j('out_fail')
    e('53 d2 fe 75 db 00 75 dd 00 7c 0e 7e 40')
    l('out_fifo');e('90 ff dc e0 75 83 82 8c 82 f0 0c');b('de','out_fifo')
    e('90 82 0e')
    for value in b'S6C1\x01\x01':expect(value)
    e('90 82 18');expect(0x74);expect(1)
    e('e0 54 fc 60 03');j('out_fail')
    e('a3 e0 c3 94 33 40 03');j('out_fail')
    e('90 82 1f e0 c3 94 08 40 03');j('out_fail')
    e('e0');b('b4 07','reserved_bytes')
    e('90 82 1e e0 c3 94 d1 40 03');j('out_fail')
    l('reserved_bytes');e('90 82 20 7e 2c')
    l('reserved_loop');e('e0 60 03');j('out_fail')
    e('a3');b('de','reserved_loop')
    e('90 82 0e 7e 3e');c('crc')
    e('e0 6a 60 03');j('out_fail')
    e('a3 e0 6b 60 03');j('out_fail')
    # Construct journal format 2 with the incoming 4-byte sequence and 8-byte body.
    e('90 80 10 74 a5 f0 a3 74 02 f0 7c 14 7d 12 7e 0c')
    l('make_record');e('75 83 82 8c 82 e0 75 83 80 8d 82 f0 0c 0d');b('de','make_record')
    e('90 80 11 7e 0d');c('crc');e('ea f0 a3 eb f0')
    # Invalidate marker first. On every byte, reject either I2C failure or a different readback.
    e('78 00 7e 00')
    l('save_byte');e('ee fd');c('write');require_carry()
    c('read');require_carry()
    e('ee 6d 60 03');j('io_fail')
    e('08');b('b8 10','next_byte')
    e('78 00 7d a5');c('write');require_carry();c('read');require_carry()
    e('64 a5 60 03');j('io_fail')
    e('75 db 10 75 dd 00 75 f9 00 d0 94 d0 a8 02 36 c6')
    l('next_byte');e('e8 24 10 f5 82 75 83 80 e0 fe');j('save_byte')
    l('io_fail');c('stop')
    l('out_fail');e('d0 94 d0 a8 02 37 5e')
    l('stock_out');e('02 26 ad')
    l('crc');e('7a ff 7b ff')
    l('crc_byte');e('e0 6b fb a3 79 08')
    l('crc_bit');e('c3 ea 33 fa eb 33 fb');b('50','crc_next')
    e('ea 64 21 fa eb 64 10 fb')
    l('crc_next');b('d9','crc_bit');b('de','crc_byte');e('22')
    emit_serial_primitives(e,l,c,b)
    for offset,name in absolute.items():code[offset:offset+2]=labels[name].to_bytes(2,'big')
    for offset,name in relative.items():
        distance=labels[name]-(start+offset+1)
        assert -128<=distance<=127,(name,distance)
        code[offset]=distance&255
    patches={0x3800:bytes(code),0x433:b'\x45\x96',0x1f9f:b'\x02'+labels['setup'].to_bytes(2,'big'),
             0x24c0:b'\x12'+labels['out'].to_bytes(2,'big')}
    for address in (0x1948,0x452,0x3ef0):
        patches[address]=usb[address]
    assert start+len(code)<0x3ef0
    populated,_=parse_hex(HEX.read_text().splitlines())
    assert all(a not in populated for a in range(start,start+len(code)))
    assert stock[0x24c0:0x24c3]==b'\x12\x26\xad'
    image=bytearray(stock[:16384])
    for address,patch in patches.items():image[address:address+len(patch)]=patch
    assert image[0x3f40:]==stock[0x3f40:16384]
    return stock,bytes(image),patches


def main():
    stock,image,patches=build()
    QA.mkdir(exist_ok=True);OUT.mkdir(exist_ok=True)
    transport.QA=QA
    run=transport.run
    (QA/'stock.bin').write_bytes(stock)
    (QA/'probe.bin').write_bytes(image.ljust(65536,b'\xff'))
    target=QA/TARGET
    target.write_text(encode_hex(image),encoding='ascii')
    addresses,_=parse_hex(target.read_text().splitlines())
    assert len(addresses)==16384 and bytes(addresses[i] for i in range(16384))==image
    source=(WORK/'simulate_stock_control.c').read_text().split('int main(int argc,char **argv)')[0]
    model=(WORK/'stock_boot_i2c_model.inc').read_text()
    model=model.replace('if(bus_word!=0x3ffe)bus_fault(cpu,__LINE__);','if(bus_word<0x3f80 || bus_word>=0x3f90)bus_fault(cpu,__LINE__);')
    model=model.replace('bus_pending=0;}bus_mode=0;', 'bus_pending=0;busy_polls=busy_mode==2?1000:busy_mode==1?2:0;}bus_mode=0;')
    model=model.replace('unsigned p=cpu->mSFR[address-128],input=', 'if((readlimit==64 && readn>0 && readn<64) || sentn){bus_fault(cpu,__LINE__);return;}unsigned p=cpu->mSFR[address-128],input=')
    model=model.replace('if(bus_ack)bit=0;', 'if(bus_ack){bit=0;if(bus_index==0 && (deny_address || busy_polls)){bit=1;if(busy_polls)busy_polls--;}if(bus_index==3 && bus_word==deny_word)bit=1;}')
    source+='\nstatic uint8_t eeprom[16384];static unsigned wp,tag_writes,tag_reads,read_count,busy_polls,busy_mode,deny_address,deny_word;\n'+model
    source+=(WORK/'verify_fixed64_eeprom_9645.inc').read_text()
    (QA/'verify.c').write_text(source)
    emu=['work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c']
    run('COMPILE',['gcc','-O2','-Iwork/emu8051',str(QA/'verify.c'),*emu,'-o',str(QA/'verify.exe')])
    cpu=run('CPU',[str(QA/'verify.exe'),str(QA/'probe.bin')])
    boot=(WORK/'qa-at24-usb-store-batch/boot_verify.c').read_text()
    boot=boot.replace('sent[12]!=0x07','sent[12]!=0x45').replace('mPC==0x3a00','mPC==0x3800')
    (QA/'boot_verify.c').write_text(boot)
    run('BOOT_COMPILE',['gcc','-O2','-Iwork','-Iwork/emu8051',str(QA/'boot_verify.c'),'work/stock_boot_live_bank.c',*emu,'-o',str(QA/'boot.exe')])
    run('BOOT',[str(QA/'boot.exe'),str(QA/'stock.bin'),str(QA/'probe.bin')])
    run('UPDATER',['python','work/check_candidate_updater_transfer.py','--candidate',str(target),'--report',str(QA/'UPDATER_TRANSFER.json')])
    collector=QA/'COLLECT_FIXED64_EEPROM_9645.ps1'
    collector.write_text(make_collector(),encoding='utf-8')
    run('COLLECTOR',['pwsh','-NoProfile','-File',str(collector),'-SelfTest'])
    manifest={'status':'PASS_PC','revision':'9645','hex_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
              'slot_b':'3F80..3F8F','pending_guard':True,'crc_and_settings_validation':True,
              'cpu':cpu,'patches':{hex(a):len(b) for a,b in patches.items()},
              'settings_applied':False,'hardwareBringupApproved':False}
    (OUT/'MANIFEST.json').write_text(json.dumps(manifest,indent=2)+'\n',encoding='utf-8')
    names=(TARGET,collector.name,'CPU.log','BOOT.log','UPDATER.log','UPDATER_TRANSFER.json','COLLECTOR.log')
    for name in names:
        shutil.copy2(QA/name,OUT/name)
    shutil.copy2(WORK/'USB_EEPROM_9645_README_JA.md',OUT/'README_JA.md')
    with zipfile.ZipFile(OUT.parent/'USB_EEPROM_9645_DIAGNOSTIC.zip','w',zipfile.ZIP_DEFLATED) as archive:
        for name in (*names,'README_JA.md','MANIFEST.json'):archive.write(OUT/name,name)
    print(OUT/TARGET,manifest['hex_sha256'])


if __name__=='__main__':
    main()
