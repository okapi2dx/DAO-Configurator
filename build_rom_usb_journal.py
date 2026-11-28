"""Integrated application constrained to the stock 0x3F40 ROM limit."""
from pathlib import Path
import sys

from build_optimized_usb_journal import build_optimized_usb_journal
from build_fine_record_restore import build_fine_record_restore
from verify_oem_integration import load_hex

BOOT = 0x2931
READER = 0x0540
RESTORE = 0x29df
SETTER = 0x3c27
BOOT_CONT = 0x3e48


def build_rom_usb_journal(work: Path) -> bytes:
    sys.path.insert(0, str(work))
    try:
        from trace8051 import decode
        from audit_stock_usb_dispatch_reachability import build_graph, LISTING
        stock = load_hex(Path(__file__).with_name('SS001_v1.23_stock.hex'))
        nodes, graph, _ = build_graph(stock, LISTING.read_text(encoding='utf-8'))
    finally:
        sys.path.pop(0)
    source = build_optimized_usb_journal(work)
    image = bytearray(source)
    # Audit complete OEM function gaps. All three indirect dispatch sites
    # are modeled by the stock graph (two indexed tables and inline switch).
    assert {pc for pc, d in nodes.items() if d['op'] == 0x73} == {0x0da9, 0x246d, 0x2a4e}
    for start, end in ((0x2931, 0x29c6), (0x29df, 0x2a34), (0x0540, 0x056f)):
        assert not any(start <= pc+i < end for pc,d in nodes.items() for i in range(d['length']))
        assert not any(start <= target < end for edges in graph.values() for target in edges)
        assert not any(d['op']==0x90 and start <= int.from_bytes(bytes.fromhex(d['bytes'])[1:], 'big') < end for d in nodes.values())
    # The obsolete 47-byte report descriptor is replaced by the integrated
    # 63-byte descriptor. The stock report pointer occurs exactly once.
    old_descriptor_pointer = bytes.fromhex('75 57 05 75 58 40')
    assert bytes(stock.get(i, 255) for i in range(0x3798)).count(old_descriptor_pointer) == 1
    assert source[:0x3798].count(old_descriptor_pointer) == 0
    assert bytes.fromhex('75 47 3f 75 56 ff 75 57 3e 75 58 f0') in source[0x1930:0x1970]

    def patch(at, old, new):
        assert image[at:at+len(old)] == old and len(old)==len(new), hex(at)
        image[at:at+len(new)] = new

    def put(at, limit, data):
        assert at+len(data)<=limit, (hex(at),len(data),hex(limit))
        image[at:at+len(data)] = data

    def long(op, target):
        return bytes([op])+target.to_bytes(2,'big')

    # Relocate a self-contained instruction stream and shorten absolute
    # calls/jumps when their destination shares the destination's 2 KiB page.
    def relocate(start, end, dest, overrides=None, shorten=False):
        overrides = overrides or {}
        instructions=[]
        pc=start
        while pc<end:
            d=decode(source,pc); instructions.append(d); pc+=d['length']
        assert pc==end
        mapping={}; out_pc=dest; sizes=[]
        for d in instructions:
            pc=d['address']; mapping[pc]=out_pc
            n=d['length']; target=overrides.get(d['target'],d['target'])
            if shorten and d['op'] in (2,18) and target is not None and not start<=target<end and (out_pc+2)>>11==target>>11:
                n=2
            sizes.append(n);out_pc+=n
        out=bytearray()
        for d,n in zip(instructions,sizes):
            pc=d['address']; op=d['op']; raw=bytearray(source[pc:pc+d['length']]); new_pc=mapping[pc]
            target=overrides.get(d['target'],d['target']); target=mapping.get(target,target)
            if target is not None:
                if op in (2,18):
                    raw=bytearray([op])+target.to_bytes(2,'big') if n==3 else bytearray([(0x11 if op==18 else 1)|((target>>3)&0xe0),target&255])
                elif op&31 in (1,17):
                    assert (new_pc+2)>>11==target>>11
                    raw=bytearray([(op&31)|((target>>3)&0xe0),target&255])
                else:
                    delta=target-(new_pc+n);assert -128<=delta<=127,(hex(pc),delta)
                    raw[-1]=delta&255
            out.extend(raw)
        return bytes(out)

    # Preserve OEM startup call and stack semantics. The first half ends in
    # a bridge to the second; the conditional skip targets that same bridge.
    boot1_len=0x4576-0x4500
    first=relocate(0x4500,0x4576,BOOT,{0x4576:BOOT+boot1_len})+long(2,BOOT_CONT)
    quotient=BOOT+len(first)
    put(BOOT,0x29c6,first+relocate(0x4640,0x465c,quotient))
    second=relocate(0x4576,0x45f1,BOOT_CONT,{0x4200:RESTORE})
    reader_tail=BOOT_CONT+len(second)
    tail=relocate(0x411b,0x4143,reader_tail)
    assert tail.endswith(bytes.fromhex('c3 22'))
    # Valid/invalid records return A=0; a serial I/O failure returns A=1.
    # Never treat an unreadable slot as erased and overwrite its contents.
    put(BOOT_CONT,0x3ef0,second+tail[:-2]+bytes.fromhex('e4 c3 22'))
    # Serial-read failure is handled locally before crossing ROM regions.
    reader_front=bytearray(source[0x4100:0x411b]);reader_front[0x410c-0x4100]=0x11
    put(READER,0x056f,reader_front+long(2,reader_tail)+bytes.fromhex('d0 e0 74 01 c3 22'))
    restore=build_fine_record_restore(RESTORE,READER,defaults_initialized=True,
                                      distinguish_read_failure=True)
    put(RESTORE,0x2a34,restore)
    # Reuse the retired boot wrapper's region for the transactional USB
    # setter. Page-local ACALL/AJMP shorten the setter and legacy flag helper.
    assert source[0x3c60:0x3c63]==bytes.fromhex('02 45 00')
    setter=relocate(0x4400,0x4473,SETTER,shorten=True)
    flags=SETTER+len(setter)
    put(SETTER,0x3caf,setter+relocate(0x4700,0x4717,flags,shorten=True))
    patch(0x2381,long(18,0x3c60),long(18,BOOT))
    for old,new,op in ((0x4400,SETTER,2),(0x4700,flags,2),(0x4640,quotient,18)):
        needle=long(op,old);count=source[0x3798:0x3f40].count(needle)
        assert count==(2 if old==0x4400 else 1)
        # Use known occurrences in the unmodified reference, never scan newly
        # inserted bytes as if they were references.
        at=0x3798
        for _ in range(count):
            at=source.index(needle,at,0x3f40);patch(at,needle,long(op,new));at+=3
    # Keep updater/data trailer byte-for-byte; clear emulator extension.
    assert image[0x3f40:0x4000]==source[0x3f40:0x4000]
    image[0x4000:]=b'\xff'*(len(image)-0x4000)
    image[0x433:0x435] = bytes.fromhex('67 96')
    return bytes(image)


if __name__ == '__main__':
    import argparse
    from build_phase_probe import write_phase_hex

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    args = parser.parse_args()
    image = build_rom_usb_journal(args.legacy_work.resolve())
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(address, 255) for address in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
