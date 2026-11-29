"""Conservative standard-8051 control-flow tracer; unknown vendor opcodes stop tracing.
Indirect jumps are recorded, never guessed. No USB access or firmware modification.
"""
from pathlib import Path
import json
from collections import defaultdict

# Instruction lengths indexed by high and low opcode nibbles.
LENGTHS = [
 '1231121111111111', '3231121111111111',
 '3211221111111111', '3211221111111111',
 '2223221111111111', '2223221111111111',
 '2223221111111111', '2221232222222222',
 '2221132222222222', '3221221111111111',
 '2221112222222222', '2221333333333333',
 '2221121111111111', '2221131122222222',
 '1211121111111111', '1211121111111111']
def decode(mem, pc):
    op=mem[pc]; n=int(LENGTHS[op>>4][op&15]); b=bytes(mem[pc+i] for i in range(n))
    end=pc+n; target=None; flow='next'; name=f'OP_{op:02X}'
    if op&31 in (1,17):
        target=(end&0xf800)|((op&0xe0)<<3)|b[1]
        flow='call' if op&31==17 else 'jump'; name='ACALL' if flow=='call' else 'AJMP'
    elif op in (2,18):
        target=int.from_bytes(b[1:3],'big');flow='call' if op==18 else 'jump';name='LCALL' if op==18 else 'LJMP'
    elif op in (0x22,0x32,0x73,0xa5):
        flow='stop';name={0x22:'RET',0x32:'RETI',0x73:'JMP @A+DPTR',0xa5:'VENDOR/RESERVED'}[op]
    elif op in (0x10,0x20,0x30,0x40,0x50,0x60,0x70,0x80,0xd5) or 0xb4<=op<=0xbf or 0xd8<=op<=0xdf:
        target=(end+int.from_bytes(b[-1:],'big',signed=True))&65535
        flow='jump' if op==0x80 else 'branch'
        name={0x10:'JBC',0x20:'JB',0x30:'JNB',0x40:'JC',0x50:'JNC',0x60:'JZ',0x70:'JNZ',0x80:'SJMP',0xd5:'DJNZ direct'}.get(op,'CJNE' if op<0xc0 else 'DJNZ Rn')
    elif op==0x75:name=f'MOV direct {b[1]:02X},#{b[2]:02X}'
    elif op==0x90:name=f'MOV DPTR,#{int.from_bytes(b[1:3],"big"):04X}'
    elif op in (0x43,0x53,0x63):name=f'{ {0x43:"ORL",0x53:"ANL",0x63:"XRL"}[op]} direct {b[1]:02X},#{b[2]:02X}'
    elif op in (0xc2,0xd2,0xb2):name=f'{ {0xc2:"CLR",0xd2:"SETB",0xb2:"CPL"}[op]} bit {b[1]:02X}'
    elif op==0xe5:name=f'MOV A,direct {b[1]:02X}'
    elif op==0xf5:name=f'MOV direct {b[1]:02X},A'
    elif op==0xe0:name='MOVX A,@DPTR'
    elif op==0xf0:name='MOVX @DPTR,A'
    elif op==0x93:name='MOVC A,@A+DPTR'
    elif op==0x85:name=f'MOV direct {b[2]:02X},direct {b[1]:02X}'
    return {'address':pc,'bytes':b.hex(' '),'op':op,'length':n,'name':name,'flow':flow,'target':target}

def main():
    root=Path(__file__).resolve().parents[1]; mem={}
    source=Path(r'C:\Users\mroka\Downloads\SS001_v1.23\SS001_v1.23\SS001_v1.23.hex')
    for line in source.read_text().splitlines():
        r=bytes.fromhex(line[1:]);assert len(r)==r[0]+5 and sum(r)%256==0
        if r[3]==0:
            base=int.from_bytes(r[1:3],'big')
            for i,b in enumerate(r[4:-1]):mem[base+i]=b
        else:assert r[3]==1
    # 0DA9 uses DPTR=0DAA and A=3*(RAM[4B]&0x0f), verified byte-for-byte.
    # Each of its sixteen entries is an LJMP; reject a changed firmware image.
    dispatch_signature=bytes.fromhex('90 0d aa e5 4b 54 0f f8 28 28 73')
    assert bytes(mem[a] for a in range(0x0d9f,0x0daa)) == dispatch_signature
    table_entries=[0x0daa+3*i for i in range(16)]
    assert all(mem[a]==0x02 and a+2 in mem for a in table_entries)
    # A <- direct D4. CJNE A,#14 falls through with carry = (A < 14),
    # JNC exits, otherwise A is tripled and used in this LJMP table.
    assert bytes(mem[a] for a in range(0x245c,0x246e)) == bytes.fromhex(
        'af d4 ef b4 14 00 40 03 02 25 09 90 24 6e f8 28 28 73')
    irq_table_entries=[0x246e+3*i for i in range(20)]
    assert all(mem[a]==0x02 and a+2 in mem for a in irq_table_entries)
    # Additional candidate vector at 0043 is an LJMP immediately before a device
    # descriptor. Its interrupt source and even vector status are not established.
    assert bytes(mem[a] for a in range(0x43,0x46)) == bytes.fromhex('02 24 49')
    seeds=[0,3,11,19,27,0x43]+table_entries+irq_table_entries
    pending=seeds[:]; instructions={}; owners={}; conflicts=[]; missing=[]
    switch_tables={}
    while pending:
        pc=pending.pop()
        if pc in instructions:continue
        if pc in owners and owners[pc]!=pc:
            conflicts.append([pc,owners[pc]]);continue
        try:d=decode(mem,pc)
        except KeyError:missing.append(pc);continue
        if any(pc+i in owners and owners[pc+i]!=pc for i in range(d['length'])):
            conflicts.append([pc,'overlapping instruction']);continue
        instructions[pc]=d
        for i in range(d['length']):owners[pc+i]=pc
        if d['target'] is not None:pending.append(d['target'])
        if d['flow']=='call' and d['target']==0x2a34:
            # 2A34 pops the caller's return address as a table pointer and
            # jumps to a matching 16-bit target. It never returns into the data.
            pos=pc+d['length']; entries=[]
            while True:
                assert pos+3 in mem and len(entries)<64
                target=(mem[pos]<<8)|mem[pos+1]
                if target==0:
                    default=(mem[pos+2]<<8)|mem[pos+3]
                    pending.append(default);break
                entries.append({'value':mem[pos+2],'target':target})
                pending.append(target);pos+=3
            switch_tables[f'{pc:04X}']={'entries':entries,'default':default}
        elif d['flow'] in ('next','call','branch'):pending.append(pc+d['length'])
    sfr=defaultdict(list); bits=defaultdict(list)
    direct_ops={0x05,0x15,0x25,0x35,0x42,0x43,0x45,0x52,0x53,0x55,0x62,0x63,0x65,0x75,0x95,0xb5,0xc0,0xc5,0xd0,0xd5,0xe5,0xf5}
    bit_ops={0x10,0x20,0x30,0x72,0x82,0x92,0xa0,0xa2,0xb0,0xb2,0xc2,0xd2}
    for pc,d in sorted(instructions.items()):
        op=d['op'];b=bytes.fromhex(d['bytes']);direct=[]
        if op in direct_ops or 0x86<=op<=0x8f or 0xa6<=op<=0xaf:direct=[b[1]]
        if op==0x85:direct=[b[1],b[2]]
        for a in direct:
            if a>=128:sfr[f'{a:02X}'].append(f'{pc:04X}: {d["bytes"]} {d["name"]}')
        if op in bit_ops and b[1]>=128:bits[f'{b[1]&0xf8:02X}.{b[1]&7}'].append(f'{pc:04X}: {d["bytes"]} {d["name"]}')
    result={'instruction_count':len(instructions),'covered_bytes':len(owners),'conflicts':conflicts,'missing_addresses':sorted(set(missing)),
      'indirect_or_vendor_stops':[d for d in instructions.values() if d['op'] in (0x73,0xa5)],'sfr_accesses':sfr,'sfr_bit_accesses':bits,
      'resolved_dispatch':{'instruction':'0x0DA9','table':'0x0DAA','entries':16,'index':'3 * (RAM[0x4B] & 0x0F)'},
      'candidate_interrupt_dispatch':{'entry':'0x0043','instruction':'0x246D','table':'0x246E','entries':20,'index':'3 * SFR D4, if D4 < 0x14','interrupt_source':'unknown'},
      'inline_switch_tables':switch_tables,
      'limitations':'Standard 8051 interpretation; vendor extensions and other computed dispatch unresolved. SFR function/pin mapping not established.'}
    (root/'outputs'/'SS001-control-flow-evidence.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    lines=['; Conservative reachable standard-8051 listing. OP_xx labels are undecoded mnemonics, not unknown lengths.']
    for pc,d in sorted(instructions.items()):
        target='' if d['target'] is None else f' -> {d["target"]:04X}'
        lines.append(f'{pc:04X}: {d["bytes"]:<9} {d["name"]}{target}')
    (root/'outputs'/'SS001-reachable-8051.txt').write_text('\n'.join(lines),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k not in ('sfr_accesses','sfr_bit_accesses')},indent=2))
    print('SFR access counts:',{k:len(v) for k,v in sfr.items()})

if __name__=='__main__': main()
