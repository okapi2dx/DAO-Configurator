"""Compact the two OEM USB descriptor/feature selection routines in REV9668."""
import argparse
from collections import Counter
from pathlib import Path
import sys

from build_phase_probe import write_phase_hex
from build_rom_usb_journal_9668 import build_rom_usb_journal_9668
from verify_oem_integration import load_hex


def ljmp(target):
    return b'\x02' + target.to_bytes(2, 'big')


def ajmp(origin, target):
    assert (origin + 2) >> 11 == target >> 11, (hex(origin), hex(target))
    return bytes([1 | ((target >> 3) & 0xe0), target & 255])


def compact_dispatch(image, decode, nodes, graph, start, end, continuation,
                     feature=False, dense=False, extra_dense=False):
    source = bytes(image)
    # Only the initial entry may be reached from outside the relocated body.
    assert {target for pc, edges in graph.items() if not start <= pc < end
            for target in edges if start <= target < end} == {start}
    assert not any(d['op'] == 0x90 and start <= int.from_bytes(
        bytes.fromhex(d['bytes'])[1:], 'big') < end for d in nodes.values())
    assert {pc for pc, d in nodes.items() if d['op'] == 0x73} == {0x0da9, 0x246d, 0x2a4e}

    # Each replacement consists solely of the original MOV direct,#imm
    # operations and a tail jump. No accumulator, PSW, register or stack
    # changes are introduced. Keep the original continuation at its address.
    blocks = []
    removed = set()
    pc = start
    while pc < end:
        d = decode(source, pc)
        assert pc in nodes, hex(pc)
        raw = source[pc:pc + 15]
        full = (len(raw) == 15 and raw[:3] == b'\x75\x46\x00'
                and raw[3:5] == b'\x75\x47'
                and raw[6:9] == b'\x75\x56\xff'
                and raw[9:11] == b'\x75\x57'
                and raw[12:14] == b'\x75\x58')
        pointer = (raw[:3] == b'\x75\x56\xff'
                   and raw[3:5] == b'\x75\x57' and raw[6:8] == b'\x75\x58')
        n = 15 if full else 9 if pointer and not feature else 0
        if n and pc + n <= end:
            tail = decode(source, pc + n) if pc + n < end else None
            terminal = ((tail is not None and tail['flow'] == 'jump'
                         and tail['target'] == continuation)
                        or (feature and pc + n == end))
            if terminal:
                limit = pc + n + (tail['length'] if tail else 0)
                if feature:
                    assert full and raw[5] == 0x40
                    prefix, helper = raw[9:15], 'feature'
                elif full:
                    prefix, helper = raw[3:6] + raw[9:15], 'full'
                else:
                    prefix, helper = raw[3:9], 'pointer'
                blocks.append((pc, prefix, helper))
                removed.update(range(pc + 1, limit))
                pc = limit
                continue
        blocks.append((pc, source[pc:pc + d['length']], d))
        pc += d['length']
    assert pc == end
    # No branch (including an indirect dispatch edge) may enter an omitted
    # instruction from outside its original MOV/jump sequence.
    for origin, edges in graph.items():
        for target in edges:
            if target in removed:
                assert target == origin + nodes[origin]['length'] and nodes[origin]['flow'] == 'next', (hex(origin), hex(target))

    # Factor repeated descriptor-pointer high bytes as well. A group with
    # three or more callers saves ROM even after adding its shared AJMP.
    # With a page-local jump, two callers save one byte as well.
    groups = {}
    if dense:
        counts = Counter((operation, raw[-4]) for _, raw, operation in blocks
                         if isinstance(operation, str))
        groups = {key: f'{key[0]}_{key[1]:02x}' for key, count in counts.items()
                  if count >= (2 if extra_dense and (start >> 11) == (continuation >> 11) else 3)}
        factored = []
        for old, raw, operation in blocks:
            if isinstance(operation, str):
                assert raw[-6:-4] == b'\x75\x57' and raw[-3:-1] == b'\x75\x58'
                key = (operation, raw[-4])
                if key in groups:
                    raw, operation = raw[:-6] + raw[-3:], groups[key]
            factored.append((old, raw, operation))
        blocks = factored

    def helper_jump_size(origin):
        # All shared tails are in the second 2 KiB page of these routines.
        return 2 if dense and (origin + 2) >> 11 == continuation >> 11 else 3

    mapping = {}
    short_jumps = set()
    cursor = start
    for old, raw, operation in blocks:
        mapping[old] = cursor
        if (extra_dense and not isinstance(operation, str)
                and operation['op'] == 0x02
                and operation['target'] in (continuation, end)
                and (cursor + 2) >> 11 == continuation >> 11):
            short_jumps.add(old)
        cursor += len(raw) + (helper_jump_size(cursor + len(raw))
                              if isinstance(operation, str) else -int(old in short_jumps))

    # Nearby bridges also keep the original short conditional branches in
    # range when their original destinations are near the end of the body.
    bridges = {continuation: cursor}
    tail = bytearray()

    def append_jump(target):
        origin = cursor + len(tail)
        tail.extend(ajmp(origin, target) if helper_jump_size(origin) == 2 else ljmp(target))

    append_jump(continuation)
    if not feature:
        bridges[0x199b] = cursor + len(tail)
        append_jump(0x199b)
    helpers = {}
    if feature:
        helpers['feature'] = cursor + len(tail)
        tail.extend(bytes.fromhex('75 46 00 75 47 40 75 56 ff'))
        append_jump(continuation)
    else:
        helpers['full'] = cursor + len(tail)
        tail.extend(bytes.fromhex('75 46 00'))
        helpers['pointer'] = cursor + len(tail)
        tail.extend(bytes.fromhex('75 56 ff'))
        append_jump(continuation)
    for (operation, high), group in groups.items():
        helpers[group] = cursor + len(tail)
        tail.extend(bytes([0x75, 0x57, high]))
        append_jump(helpers[operation])

    code = bytearray()
    for old, raw, operation in blocks:
        new = mapping[old]
        if isinstance(operation, str):
            origin = new + len(raw)
            target = helpers[operation]
            code.extend(raw + (ajmp(origin, target) if helper_jump_size(origin) == 2 else ljmp(target)))
            continue
        d = operation
        target = d['target']
        if target is not None:
            target = mapping.get(target, bridges.get(target, target))
            if d['op'] == 0x02:
                raw = ajmp(new, target) if old in short_jumps else ljmp(target)
            elif d['op'] & 31 in (1, 17):
                assert (new + 2) >> 11 == target >> 11
                raw = bytes([(d['op'] & 31) | ((target >> 3) & 0xe0), target & 255])
            else:
                assert d['flow'] in ('branch', 'jump'), d
                delta = target - new - len(raw)
                assert -128 <= delta <= 127, (hex(old), delta)
                raw = raw[:-1] + bytes([delta & 255])
        code.extend(raw)
    assert start + len(code) == cursor
    code.extend(tail)
    assert len(code) < end - start
    image[start:end] = code.ljust(end - start, b'\xff')
    return start + len(code), end


def build_rom_usb_compact_9668(work, *, with_regions=False, dense=False, extra_dense=False):
    baseline = build_rom_usb_journal_9668(work)
    image = bytearray(baseline)
    sys.path.insert(0, str(work))
    try:
        from trace8051 import decode
        from audit_stock_usb_dispatch_reachability import build_graph, LISTING
        stock = load_hex(Path(__file__).with_name('SS001_v1.23_stock.hex'))
        nodes, graph, _ = build_graph(stock, LISTING.read_text(encoding='utf-8'))
    finally:
        sys.path.pop(0)
    regions = [compact_dispatch(image, decode, nodes, graph, 0x1780, 0x199b, 0x199e, dense=dense, extra_dense=extra_dense),
               compact_dispatch(image, decode, nodes, graph, 0x1cc6, 0x1dc3, 0x1dc3, feature=True, dense=dense, extra_dense=extra_dense)]
    assert image[0x3f40:] == baseline[0x3f40:]
    assert all(image[a:b] == b'\xff' * (b-a) for a,b in regions)
    return (bytes(image), regions) if with_regions else bytes(image)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('legacy_work', type=Path)
    parser.add_argument('destination', type=Path)
    parser.add_argument('--dense', action='store_true')
    args = parser.parse_args()
    work = args.legacy_work.resolve()
    image, regions = build_rom_usb_compact_9668(work, with_regions=True, dense=args.dense)
    baseline = build_rom_usb_journal_9668(work)
    write_phase_hex(image, args.destination)
    exported = load_hex(args.destination)
    assert bytes(exported.get(address, 255) for address in range(0x4000)) == image[:0x4000]
    assert not any(address >= 0x4000 for address in exported)
    for start, end in regions:
        print(f'Reclaimed {start:04X}..{end-1:04X}: {end-start} bytes')
    print(f'Non-FF application bytes: {sum(b != 255 for b in baseline[:0x3f40])} -> {sum(b != 255 for b in image[:0x3f40])}')
