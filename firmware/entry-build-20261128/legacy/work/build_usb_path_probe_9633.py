"""Offline-only direct FIFO / generic reader / reversible XDATA comparison."""
import hashlib, json, subprocess, shutil, zipfile
from audit_updater_hex_envelope import ROOT, HEX, parse_hex
from audit_boot_memory_hypotheses import audit
from build_at24c128_image import encode_hex

OUT = ROOT / 'outputs/ss001-firmware/experimental-usb-path-9633'
QA = ROOT / 'work/qa-usb-path-9633'

def build():
    audit(HEX.read_bytes())
    memory, _ = parse_hex(HEX.read_text().splitlines())
    stock = bytes(memory.get(i, 255) for i in range(65536))
    image = bytearray(stock[:16384]); code = bytearray(); labels = {}; refs = []
    def emit(h): code.extend(bytes.fromhex(h))
    def label(n): labels[n] = 0x3800 + len(code)
    def jump(n):
        emit('02'); refs.append((len(code), n)); emit('00 00')
    def eq(d, v):
        emit(f'e5 {d:02x} 64 {v:02x} 60 03'); jump('fallback')
    def fifo(): emit('90 ff dc f0')
    def constants(values):
        for v in values: emit(f'74 {v:02x}'); fifo()
    def direct(address):
        emit(f'90 {address >> 8:02x} {address & 255:02x} e0'); fifo()
    def movc(address):
        emit(f'90 {address >> 8:02x} {address & 255:02x} e4 93'); fifo()
    def generic(address, tag=1):
        emit(f'7b {tag:02x} 7a {address >> 8:02x} 79 {address & 255:02x} 12 29 c6'); fifo()
    def reversible_block(address, pattern, baseline=False):
        if baseline:
            for a in range(address,address+4): direct(a)
        # Only the stock runtime AF80 state may perform the reversible trial.
        emit('e5 af 64 80 60 03'); jump('skip_'+hex(address))
        # Save on the CPU stack, never in the unqualified XDATA under test.
        for a in range(address, address + 4): emit(f'90 {a >> 8:02x} {a & 255:02x} e0 c0 e0')
        for i, v in enumerate(pattern): emit(f'90 {(address+i) >> 8:02x} {(address+i) & 255:02x} 74 {v:02x} f0')
        for a in range(address, address + 4): direct(a)
        for a in range(address, address + 4): generic(a)
        for a in reversed(range(address, address + 4)): emit(f'd0 e0 90 {a >> 8:02x} {a & 255:02x} f0')
        for a in range(address, address + 4): direct(a)
        jump('done_'+hex(address))
        label('skip_'+hex(address))
        for _ in range(3):
            for a in range(address,address+4): direct(a)
        label('done_'+hex(address))
    label('setup')
    emit('30 32 03'); jump('fallback')  # Update mode stays completely stock.
    for d, v in [(0x4a,0xa1),(0x4b,1),(0x4c,0),(0x4d,3),(0x4e,0),(0x4f,0),(0x51,0)]: eq(d,v)
    emit('e5 50 b4 40 03'); jump('reply'); eq(0x50,65)
    label('reply')
    emit('c0 a8 c2 af c0 e0 c0 d0 75 d0 00 c0 f0 c0 82 c0 83')
    for r in range(8): emit(f'c0 {r:02x}')
    emit('c0 db c0 dd af db ae dd 75 db 10 75 dd 00')
    constants(b'DP33\x01')
    emit('e5 af'); fifo(); emit('ef'); fifo(); emit('ee'); fifo()
    for a in range(0x8000,0x8004): direct(a)             # 08..11 baseline A
    for a in range(0x8000,0x8004): movc(a)               # 12..15 CODE A
    reversible_block(0x8000, bytes.fromhex('55 aa 33 cc'))  # 16..27
    reversible_block(0x8010, bytes.fromhex('c3 3c 96 69'), baseline=True) # 28..43
    for a in range(0x8010,0x8014): movc(a)               # 44..47 CODE B
    for a in range(0x3d80,0x3d84): generic(a,255)        # 48..51 known CODE source
    constants(bytes.fromhex('55 aa 33 cc'))              # 52..55 direct immediate source
    for a in range(0xf0,0xf4): emit(f'78 {a:02x} e6'); fifo()  # 56..59 read-only IDATA
    emit('e5 af'); fifo(); emit('e5 d4'); fifo(); constants([1,0xa5])
    emit('75 46 00 75 47 00 75 f9 40 d0 dd d0 db')
    for r in reversed(range(8)): emit(f'd0 {r:02x}')
    emit('d0 83 d0 82 d0 f0 d0 d0 d0 e0 d0 a8 02 36 c6')
    label('fallback'); emit('e5 4a 60 03 02 1f c9 02 1f a3')
    for off,n in refs: code[off:off+2] = labels[n].to_bytes(2,'big')
    assert 0x3800 + len(code) < 0x3d00
    patches = {0x3800:bytes(code),0x1f9f:bytes.fromhex('02 38 00'),
      0x3d80:bytes.fromhex('55 aa 33 cc'),0x433:bytes.fromhex('33 96'),0x452:bytes([63,0]),
      0x1948:bytes.fromhex('f5 46 75 47 3f 75 56 ff 75 57 3d 75 58 00'),
      0x3d00:stock[0x540:0x56e]+bytes.fromhex('06 00 ff 09 01 15 00 26 ff 00 75 08 95 40 b1 02 c0')}
    assert stock[0x1f9f:0x1fa3] == bytes.fromhex('e5 4a 70 26')
    assert stock[0x1948:0x1956] == bytes.fromhex('f5 46 75 47 2f 75 56 ff 75 57 05 75 58 40')
    for a,b in patches.items():
        if a>=0x3800: assert all(i not in memory for i in range(a,a+len(b)))
        for a2,b2 in patches.items():
            if a!=a2: assert not(max(a,a2)<min(a+len(b),a2+len(b2)))
        image[a:a+len(b)] = b
    assert image[0x3f40:] == stock[0x3f40:16384]
    assert image[0x56f:0x5a1] == stock[0x56f:0x5a1]
    assert image[0x1b37:0x1ca8] == stock[0x1b37:0x1ca8] # No boot/init/AF patches.
    return stock, bytes(image), patches, labels

def run(name,args):
    result=subprocess.run(args,cwd=ROOT,capture_output=True,text=True,encoding='utf-8',errors='replace')
    (QA/(name+'.log')).write_text(result.stdout+result.stderr,encoding='utf-8')
    if result.returncode: raise RuntimeError(name+': '+result.stdout+result.stderr)
    print(result.stdout.strip()); return result.stdout.strip()

def main():
    stock,image,patches,labels=build(); OUT.mkdir(exist_ok=True); QA.mkdir(exist_ok=True)
    (QA/'stock.bin').write_bytes(stock); (QA/'probe.bin').write_bytes(image+b'\xff'*(65536-len(image)))
    target=OUT/'EXPERIMENTAL_USB_PATH_9633.hex'; target.write_text(encode_hex(image),encoding='ascii')
    parsed,_=parse_hex(target.read_text().splitlines()); assert bytes(parsed[i] for i in range(16384))==image
    sources=['work/emu8051/core.c','work/emu8051/opcodes.c','work/emu8051/disasm.c']
    run('COMPILE',['gcc','-O2','-Iwork','-Iwork/emu8051','work/verify_usb_path_9633.c',*sources,'-o',str(QA/'verify.exe')])
    cpu=run('CPU',[str(QA/'verify.exe'),str(QA/'probe.bin')])
    boot=(ROOT/'work/qa-usb-metadata-9631/boot_verify.c').read_text()
    boot=boot.replace('sent[12]!=0x31','sent[12]!=0x33')
    boot='\n'.join(line for line in boot.splitlines() if 'if(memcmp(ram+0x8010,' not in line)+'\n'
    marker='sent[13]!=0x96)return 1;'
    assert marker in boot
    boot=boot.replace(marker,marker+'''
  readn=sentn=faults=0;readlimit=8;
  setup[0]=0xa1;setup[1]=1;setup[2]=0;setup[3]=3;setup[4]=setup[5]=0;setup[6]=64;setup[7]=0;c.mSFR[0xd4-128]=4;
  if(!call(&c,0x0043)||sentn!=64||memcmp(sent,"DP33\\1",5)||sent[63]!=0xa5)return 1;
''')
    (QA/'boot_verify.c').write_text(boot)
    run('BOOT_COMPILE',['gcc','-O2','-Iwork','-Iwork/emu8051',str(QA/'boot_verify.c'),'work/stock_boot_live_bank.c',*sources,'-o',str(QA/'boot_verify.exe')])
    boot_result=run('BOOT',[str(QA/'boot_verify.exe'),str(QA/'stock.bin'),str(QA/'probe.bin')])
    run('UPDATER',['python','work/check_candidate_updater_transfer.py','--candidate',str(target),'--report',str(OUT/'UPDATER_TRANSFER.json')])
    run('COLLECTOR_SELFTEST',['pwsh','-NoProfile','-File','work/COLLECT_USB_PATH_9633.ps1','-SelfTest'])
    run('COLLECTOR_REPLAY_TESTS',['python','work/test_usb_path_collector_9633.py'])
    manifest={'revision':'9633','hex_sha256':hashlib.sha256(target.read_bytes()).hexdigest(),
       'image_bytes':len(image),'patches':{hex(a):len(b) for a,b in patches.items()},'labels':labels,
       'cpu':cpu,'boot':boot_result,'boot_hooks_added':False,'new_af_writes':False,'feature_set_requests_required':False,
       'write_trial_af_guard':'exactly80; other AF values report read-only baselines',
       'temporary_xdata_test_addresses':['8000..8003','8010..8013'],
       'hardware_test_performed':False,'hardwareBringupApproved':False,'rx_length_source_established':False}
    names=['build_usb_path_probe_9633.py','verify_usb_path_9633.c','COLLECT_USB_PATH_9633.ps1','test_usb_path_collector_9633.py']
    manifest['sources_sha256']={name:hashlib.sha256((ROOT/'work'/name).read_bytes()).hexdigest() for name in names}
    manifest['collector_tests']=json.loads((QA/'COLLECTOR_TESTS.json').read_text())
    (OUT/'MANIFEST.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    for n in ['CPU','BOOT','UPDATER','COLLECTOR_SELFTEST','COLLECTOR_REPLAY_TESTS']:shutil.copy2(QA/(n+'.log'),OUT/(n+'.log'))
    for name in names:shutil.copy2(ROOT/'work'/name,OUT/name)
    shutil.copy2(ROOT/'work/USB_PATH_9633_README_JA.md',OUT/'README_JA.md')
    shutil.copy2(QA/'FRAME.bin',OUT/'TEST_FRAME_REPLAY_ONLY.bin')
    shutil.copy2(QA/'COLLECTOR_TESTS.json',OUT/'COLLECTOR_TESTS.json')
    (OUT/'RUN_CAPTURE.cmd').write_bytes(b'@echo off\r\npwsh -NoProfile -ExecutionPolicy Bypass -File "%~dp0COLLECT_USB_PATH_9633.ps1" -Run\r\npause\r\n')
    archive=OUT.parent/'USB_PATH_9633_DIAGNOSTIC.zip'
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as z:
        for file in OUT.iterdir():
            if file.is_file():z.write(file,file.name)
    with zipfile.ZipFile(archive) as z:
        assert z.testzip() is None and hashlib.sha256(z.read(target.name)).hexdigest()==manifest['hex_sha256']
    print('Prepared offline:',target)

if __name__=='__main__': main()
