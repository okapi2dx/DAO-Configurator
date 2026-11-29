"""Offline-only actual receive metadata probe with IRAM record and direct FIFO GET; no device access."""
import hashlib, json, subprocess, shutil, zipfile
from audit_updater_hex_envelope import ROOT, HEX, parse_hex
from audit_boot_memory_hypotheses import audit
from build_at24c128_image import encode_hex

OUT = ROOT / 'outputs/ss001-firmware/experimental-usb-receive-9639'
QA = ROOT / 'work/qa-usb-receive-9639'

def build(*, numbered_gamepad=False, split_stage=False):
    from build_usb_path_probe_9633 import build as base_build
    stock,_,patches,_=base_build();code=bytearray();labels={};refs=[]
    assert not (numbered_gamepad and split_stage)
    revision=0x44 if split_stage else 0x40 if numbered_gamepad else 0x39
    report_id=1 if numbered_gamepad else 0
    interface=1 if numbered_gamepad else 0
    signature=b'UR44\x01' if split_stage else b'\x01R40\x01' if numbered_gamepad else b'UR39\x01'
    def emit(h):code.extend(bytes.fromhex(h))
    def label(n):labels[n]=0x3800+len(code)
    def jump(n):emit('02');refs.append((len(code),n));emit('00 00')
    def call(n):emit('12');refs.append((len(code),n));emit('00 00')
    def eq(d,v,n):emit(f'e5 {d:02x} 64 {v:02x} 60 03');jump(n)
    def ieq(a,v,n):emit(f'78 {a:02x} e6 64 {v:02x} 60 03');jump(n)
    def iset(a,v):emit(f'78 {a:02x} 76 {v:02x}')
    def putreg(a,reg):emit(f'78 {a:02x} e5 {reg:02x} f6')
    def prologue():
        emit('c0 a8 c2 af c0 e0 c0 d0 75 d0 00 c0 f0 c0 82 c0 83')
        for r in range(8):emit(f'c0 {r:02x}')
        emit('c0 db c0 dd')
    def epilogue():
        emit('d0 dd d0 db')
        for r in reversed(range(8)):emit(f'd0 {r:02x}')
        emit('d0 83 d0 82 d0 f0 d0 d0 d0 e0 d0 a8')
    def normal(n):emit('30 32 03');jump(n)
    def f9(a,bank):emit(f'75 db {bank:02x} 75 dd 00');putreg(a,0xf9)
    label('setup');normal('stock_setup');prologue();call('guard')
    iset(0xe2,0);iset(0xe3,0)
    if numbered_gamepad:
        # Retain the stock alternate descriptor/mode.
        emit('78 86 e6 b4 02 03')
        jump('setup_fallback')
    for d,v in [(0x4c,report_id),(0x4d,3),(0x4e,interface),(0x4f,0),(0x51,0)]:eq(d,v,'setup_fallback')
    emit('e5 4a b4 21 03');jump('set')
    eq(0x4a,0xa1,'setup_fallback');eq(0x4b,1,'setup_fallback')
    eq(0x50,64,'setup_fallback')
    label('get')
    if split_stage:
        # Recompute both CRCs after SET/OUT/IN, on the following GET.
        emit('7c 00 7d 00 7a 00 7b 00')
        ieq(0xe6,5,'reply_start')
        eq(0xaf,0x80,'reply_start')
        emit('90 82 0e 7e 40');call('stage_crc')
        emit('ac 02 ad 03 90 80 10 7e 22');call('stage_crc')
    label('reply_start');emit('75 db 10 75 dd 00 90 ff dc')
    for v in signature:emit(f'74 {v:02x} f0')
    for a in range(0xe2,0xff):emit(f'78 {a:02x} e6 f0')
    for a in [0xe0,0xe1,0xff]:emit(f'78 {a:02x} e6 f0')
    emit('e5 af f0 e5 50 f0 e5 51 f0 e5 d4 f0')
    # XOR is current-frame consistency only, never proof of lifetime integrity.
    emit('7f 00')
    for a in range(0xe2,0xff):emit(f'78 {a:02x} e6 6f ff')
    emit('ef f0')
    for v in bytes.fromhex('55 aa 33 cc'):emit(f'74 {v:02x} f0')
    if split_stage:
        emit('ec f0 ed f0 ea f0 eb f0')
        ieq(0xe6,5,'reply_zero_settings')
        eq(0xaf,0x80,'reply_zero_settings')
        for a in range(0x1c,0x22):emit(f'90 80 {a:02x} e0 f4 90 ff dc f0')
        jump('reply_tail')
        label('reply_zero_settings')
        emit('e4 f0 f0 f0 f0 f0 f0')
        label('reply_tail');emit('e4 f0 f0 f0 f0 f0 f0 f0')
    else:
        for v in bytes(17):emit(f'74 {v:02x} f0')
    emit('74 a5 f0')
    emit('75 46 00 75 47 00 75 f9 40');epilogue();emit('02 36 c6')
    label('set');eq(0x4b,9,'setup_fallback')
    eq(0x50,64,'setup_fallback')
    if split_stage:eq(0xaf,0x80,'setup_fallback')
    putreg(0xe5,0x50);iset(0xe2,1);epilogue();emit('02 36 c6')
    label('setup_fallback');epilogue()
    label('stock_setup');emit('e5 4a 60 03 02 1f c9 02 1f a3')
    label('guard');ieq(0xe0,0x55,'initialize');ieq(0xe1,revision,'initialize');ieq(0xff,0xa5,'initialize');emit('22')
    label('initialize')
    for a in range(0xe0,0x100):iset(a,0)
    iset(0xe0,0x55);iset(0xe1,revision);iset(0xff,0xa5);emit('22')
    label('out');normal('stock_out');prologue()
    ieq(0xe0,0x55,'out_fallback');ieq(0xe1,revision,'out_fallback');ieq(0xff,0xa5,'out_fallback');ieq(0xe2,1,'out_fallback')
    if split_stage:
        eq(0xaf,0x80,'out_fallback')
        emit('e5 d2 20 e0 03');jump('out_fallback') # ACC.0, not bit address D2.
    emit('78 e4 06')
    for a,r in [(0xe6,0xd4),(0xe7,0xd9),(0xe8,0xd2),(0xe9,0xd3),(0xea,0xe1),(0xeb,0xf1),(0xec,0xdb),(0xed,0xdd),(0xee,0xf9)]:putreg(a,r)
    f9(0xef,0);f9(0xf0,0x10)
    if split_stage:
        # Every high address fits in one XDATA page. No stock setup prefix writes.
        emit('53 d2 fe 75 db 00 75 dd 00 7c 0e 7e 40')
        label('drain_loop');emit('90 ff dc e0 ff 75 83 82 8c 82 f0 0c de')
        code.append((labels['drain_loop']-(0x3800+len(code)+1))&255)
        emit('90 82 0e e0 78 f4 f6 7c 0e 7d 10 7e 22')
        label('mirror_loop');emit('75 83 82 8c 82 e0 f4 75 83 80 8d 82 f0 0c 0d de')
        code.append((labels['mirror_loop']-(0x3800+len(code)+1))&255)
    else:
        emit('53 d2 fe 75 db 00 75 dd 00 78 e5 e6 fe 90 ff dc e0 ff 78 f4 f6 1e ee 70 03');jump('drained')
        label('drain_loop');emit('90 ff dc e0 ff de')
        code.append((labels['drain_loop']-(0x3800+len(code)+1))&255)
    label('drained');emit('78 f5 ef f6 78 e5 e6 78 f6 f6')
    f9(0xf1,0);f9(0xf2,0x10);putreg(0xf3,0xd2);putreg(0xfe,0xaf)
    iset(0xe2,0);iset(0xe3,1);iset(0xf7,0);iset(0xf8,0)
    emit('75 db 10 75 dd 00 75 f9 00');epilogue();emit('02 36 c6')
    label('out_fallback');epilogue()
    label('stock_out');emit('02 26 ad')
    label('in');normal('stock_in');prologue()
    ieq(0xe0,0x55,'in_fallback');ieq(0xe1,revision,'in_fallback');ieq(0xff,0xa5,'in_fallback');ieq(0xe3,1,'in_fallback')
    iset(0xe3,0);iset(0xf7,1)
    for a,r in [(0xf8,0xd4),(0xf9,0xd3),(0xfa,0xd9),(0xfb,0xe1),(0xfc,0xf1),(0xfd,0xf9)]:putreg(a,r)
    label('in_fallback');epilogue()
    label('stock_in');emit('02 35 a0')
    label('reset');normal('stock_reset');prologue();call('guard');iset(0xe2,0);iset(0xe3,0);iset(0xf7,0);iset(0xf8,0)
    if split_stage:iset(0xe6,0)
    epilogue()
    label('stock_reset');emit('02 31 10')
    if split_stage:
        # DPTR points to data, R6 is length. Return CRC16-CCITT in R3:R2.
        label('stage_crc');emit('7a ff 7b ff')
        label('crc_byte');emit('e0 6b fb a3 79 08')
        label('crc_bit');emit('c3 ea 33 fa eb 33 fb 50 06 63 02 21 63 03 10 d9')
        code.append((labels['crc_bit']-(0x3800+len(code)+1))&255)
        emit('de');code.append((labels['crc_byte']-(0x3800+len(code)+1))&255)
        emit('22')
    if numbered_gamepad:
        label('numbered_gamepad_input')
        # The stock sender has already selected DB=11/DD=00.
        emit('90 ff dc 74 01 f0 12 36 0e 75 fa 06 02 32 70')
    for off,n in refs:code[off:off+2]=labels[n].to_bytes(2,'big')
    assert 0x3800+len(code)<0x3ef0,len(code)
    patches[0x3800]=bytes(code);patches[0x433]=bytes([revision,0x96]);patches.pop(0x3d80)
    patches.pop(0x3d00)
    for a,n,anchor in [(0x24c0,'out','12 26 ad'),(0x24e8,'in','12 35 a0'),(0x24ac,'reset','12 31 10')]:
        assert stock[a:a+3]==bytes.fromhex(anchor);patches[a]=b'\x12'+labels[n].to_bytes(2,'big')
    if numbered_gamepad:
        # Place Input and Feature in the same Joystick application collection.
        # Close the original Physical collection before declaring the Feature.
        original=stock[0x56f:0x5a1]
        assert original[:6]==bytes.fromhex('05 01 09 04 a1 01') and original[-2:]==b'\xc0\xc0'
        descriptor=original[:6]+b'\x85\x01'+original[6:-1]+bytes.fromhex('06 00 ff 09 01 15 00 26 ff 00 75 08 95 3f b1 02 c0')
        assert len(descriptor)==68
        for address,old in [(0x452,b'\x2f\0'),(0x1948,bytes.fromhex('f5 46 75 47 2f 75 56 ff 75 57 05 75 58 40'))]:
            assert stock[address:address+len(old)]==old
            patches.pop(address)
        assert stock[0x46b:0x46d]==b'\x32\0'
        patches[0x46b]=bytes([len(descriptor),0])
        assert stock[0x1974:0x1983]==bytes.fromhex('75 46 00 75 47 32 75 56 ff 75 57 05 75 58 6f')
        patches[0x1974]=bytes.fromhex('75 46 00 75 47 44 75 56 ff 75 57 3e 75 58 f0')
        assert stock[0x326a:0x3270]==bytes.fromhex('12 36 0e 75 fa 05')
        patches[0x326a]=b'\x02'+labels['numbered_gamepad_input'].to_bytes(2,'big')+bytes(3)
    else:
        descriptor=stock[0x540:0x56e]+bytes.fromhex('06 00 ff 09 01 15 00 26 ff 00 75 08 95 40 b1 02 c0')
        assert len(descriptor)==63
        patches[0x452]=bytes([63,0])
        patches[0x1948]=bytes.fromhex('f5 46 75 47 3f 75 56 ff 75 57 3e 75 58 f0')
    patches[0x3ef0]=descriptor
    image=bytearray(stock[:16384]);memory,_=parse_hex(HEX.read_text().splitlines())
    for a,b in patches.items():
        if a>=0x3800:assert all(i not in memory for i in range(a,a+len(b)))
        for x,v in patches.items():
            if a!=x:assert not(max(a,x)<min(a+len(b),x+len(v)))
        image[a:a+len(b)]=b
    assert image[0x1b37:0x1ca8]==stock[0x1b37:0x1ca8]
    assert image[0x3f40:]==stock[0x3f40:16384]
    assert image[0x540:0x56e]==stock[0x540:0x56e] # stock mouse report source
    assert image[0x56f:0x5a1]==stock[0x56f:0x5a1]
    return stock,bytes(image),patches,labels

def run(name,args):
    result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    (QA/(name+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode: raise RuntimeError(name+': '+result.stdout+result.stderr)
    print(result.stdout.strip()); return result.stdout.strip()

def main():
    stock,image,patches,labels=build(); OUT.mkdir(exist_ok=True); QA.mkdir(exist_ok=True)
    (QA/'stock.bin').write_bytes(stock); (QA/'probe.bin').write_bytes(image+b'\xff'*(65536-len(image)))
    target=OUT/'EXPERIMENTAL_USB_RECEIVE_9639.hex'; target.write_text(encode_hex(image),encoding='ascii')
    parsed,_=parse_hex(target.read_text().splitlines()); assert bytes(parsed[i] for i in range(16384))==image
    sources=['work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c']
    run('COMPILE',['gcc','-O2','-Iwork','-Iwork/emu8051','work/verify_usb_receive_9639.c',*sources,'-o',str(QA/'verify.exe')])
    cpu=run('CPU',[str(QA/'verify.exe'),str(QA/'probe.bin'),str(QA/'stock.bin')])
    boot=(ROOT/'work/qa-usb-metadata-9631/boot_verify.c').read_text()
    boot=boot.replace('sent[12]!=0x31','sent[12]!=0x39')
    boot='\n'.join(line for line in boot.splitlines() if 'if(memcmp(ram+0x8010,' not in line)+'\n'
    marker='sent[13]!=0x96)return 1;'
    assert marker in boot
    boot=boot.replace(marker,marker+'''
  readn=sentn=faults=0;readlimit=8;
  setup[0]=0xa1;setup[1]=1;setup[2]=0;setup[3]=3;setup[4]=setup[5]=0;setup[6]=64;setup[7]=0;c.mSFR[0xd4-128]=4;
  if(!call(&c,0x0043)||sentn!=64||memcmp(sent,"UR39\\1",5)||sent[63]!=0xa5)return 1;
''')
    (QA/'boot_verify.c').write_text(boot)
    run('BOOT_COMPILE',['gcc','-O2','-Iwork','-Iwork/emu8051',str(QA/'boot_verify.c'),'work/stock_boot_live_bank.c',*sources,'-o',str(QA/'boot_verify.exe')])
    boot_result=run('BOOT',[str(QA/'boot_verify.exe'),str(QA/'stock.bin'),str(QA/'probe.bin')])
    run('UPDATER',['python','work/check_candidate_updater_transfer.py','--candidate',str(target),'--report',str(OUT/'UPDATER_TRANSFER.json')])
    run('COLLECTOR_SELFTEST',['pwsh','-NoProfile','-File','work/COLLECT_USB_RECEIVE_9639.ps1','-SelfTest'])
    run('COLLECTOR_REPLAY_TESTS',['python','work/test_usb_receive_collector_9639.py'])
    manifest={'revision':'9639','hex_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
       'image_bytes':len(image),'patches':{hex(a):len(b) for a,b in patches.items()},'labels':labels,
       'cpu':cpu,'boot':boot_result,'boot_hooks_added':False,'new_af_writes':False,'feature_set_requests_required':True,
       'payload_policy':'discard only; bounded SETUP-advertised drain; no settings/EEPROM save',
       'private_iram':'E0..FF diagnostic-only; not a qualified production allocation',
       'capture':'OUT before/after FIFO and next IN candidate; raw registers only',
       'diagnostic_xdata_writes':False,'rx_record_storage':'IDATA E0..FF; never XDATA8000 prefix','report_id':0,'feature_wire_bytes':64,'feature_data_bytes':64,'receive_count_source':'SETUP advertised length, not qualified actual count',
       'hardware_test_performed':False,'hardwareBringupApproved':False,'rx_length_source_established':False}
    names=['build_usb_receive_probe_9639.py','verify_usb_receive_9639.c','COLLECT_USB_RECEIVE_9639.ps1','test_usb_receive_collector_9639.py']
    manifest['sources_sha256']={name:hashlib.sha256((ROOT/'work'/name).read_bytes()).hexdigest() for name in names}
    manifest['collector_tests']=json.loads((QA/'COLLECTOR_TESTS.json').read_text())
    (OUT/'MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    for n in ['CPU','BOOT','UPDATER','COLLECTOR_SELFTEST','COLLECTOR_REPLAY_TESTS']:shutil.copy2(QA/(n+'.log'),OUT/(n+'.log'))
    for name in names:shutil.copy2(ROOT/'work'/name,OUT/name)
    shutil.copy2(ROOT/'work/USB_RECEIVE_9639_README_JA.md',OUT/'README_JA.md')
    
    shutil.copy2(QA/'FRAME.bin',OUT/'TEST_FRAME_REPLAY_ONLY.bin')
    shutil.copy2(QA/'COLLECTOR_TESTS.json',OUT/'COLLECTOR_TESTS.json')
    (OUT/'RUN_CAPTURE.cmd').write_bytes(b'@echo off\r\npwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0COLLECT_USB_RECEIVE_9639.ps1" -Run\r\npause\r\n')
    archive=OUT.parent/'USB_RECEIVE_9639_DIAGNOSTIC.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for file in OUT.iterdir():
            if file.is_file():z.write(file,file.name)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and hashlib.sha256(z.read(target.name)).hexdigest()==manifest['hex_sha256']
    print('Prepared offline:',target)

if __name__=='__main__': main()
