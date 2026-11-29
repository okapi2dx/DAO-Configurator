"""Bounded, offline graph audit of stock 8051 code; no device interaction."""
import argparse
from collections import deque
import json
from pathlib import Path

from audit_boot_memory_hypotheses import audit, parse_intel_hex
from trace8051 import decode

ROOT = Path(__file__).resolve().parents[1]
STOCK = Path(r'C:\Users\mroka\Downloads\SS001_v1.23\SS001_v1.23\SS001_v1.23.hex')
LISTING = ROOT / 'outputs' / 'SS001-reachable-8051.txt'
TARGETS = (0x1BC2, 0x1C3F, 0x1C54, 0x3673)
SEEDS = (0x2449, 0x0D9F, 0x1B37, 0x237B)
ANCHORS = {
    0x0043: '02 24 49',
    0x1B6D: '30 42 03',
    0x1BC2: 'F0',
    0x1C3F: 'F0',
    0x1C54: 'F0',
    0x237B: '12 1B 37',
    0x245C: 'AF D4 EF B4 14 00 40 03 02 25 09 90 24 6E F8 28 28 73',
    0x0D9F: '90 0D AA E5 4B 54 0F F8 28 28 73',
}


def build_graph(memory, listing_text):
    nodes = {}
    cached_lines = {}
    for line in listing_text.splitlines():
        if not line or line.startswith(';'):
            continue
        # Listing is a cached discovery aid. Every opcode is checked against HEX.
        addr = int(line[:4], 16)
        if addr in nodes:
            raise ValueError(f'duplicate instruction 0x{addr:04X}')
        nodes[addr] = decode(memory, addr)
        cached_lines[addr] = line
    for addr in ANCHORS:
        if addr not in nodes:
            raise ValueError(f'missing anchor instruction 0x{addr:04X}')
    for addr, signature in ANCHORS.items():
        expected = bytes.fromhex(signature)
        actual = bytes(memory.get(addr + i, -1) for i in range(len(expected)))
        if actual != expected:
            raise ValueError(f'stock anchor mismatch 0x{addr:04X}')
    for addr, d in nodes.items():
        line = cached_lines[addr]
        if line is None or not line[6:].lstrip().lower().startswith(d['bytes'].lower()):
            raise ValueError(f'cached instruction mismatch 0x{addr:04X}')
    # Verified indexed LJMP targets are included as explicit edges.
    tables = {}
    for entry, count, instruction in ((0x246E, 20, 0x246D), (0x0DAA, 16, 0x0DA9)):
        targets = []
        for i in range(count):
            pc = entry + 3 * i
            if memory.get(pc) != 0x02:
                raise ValueError(f'indexed LJMP mismatch 0x{pc:04X}')
            targets.append((memory[pc + 1] << 8) | memory[pc + 2])
        tables[instruction] = targets
    graph = {}
    for pc, d in nodes.items():
        edges = []
        if d['target'] is not None:
            edges.append(d['target'])
        if pc in tables:
            edges += tables[pc]
        if d['flow'] in ('next', 'branch', 'call'):
            if d['flow'] == 'call' and d['target'] == 0x2A34:
                # Special callee uses return address as inline switch data.
                pos = pc + d['length']
                for _ in range(64):
                    word = (memory[pos] << 8) | memory[pos + 1]
                    if word == 0:
                        edges.append((memory[pos + 2] << 8) | memory[pos + 3])
                        break
                    edges.append(word)
                    pos += 3
                else:
                    raise ValueError(f'unterminated inline switch 0x{pc:04X}')
            else:
                edges.append(pc + d['length'])
        # A truncated cached listing must not silently turn a known edge
        # into a non-reachability result. Unknown indirect/vendor flows
        # remain outside this bounded model and are documented separately.
        missing = [target for target in dict.fromkeys(edges) if target not in nodes]
        if missing:
            raise ValueError(f'edge boundary missing from cached listing: 0x{pc:04X} -> '
                             + ', '.join(f'0x{target:04X}' for target in missing))
        graph[pc] = tuple(dict.fromkeys(edges))
    return nodes, graph, tables


def reach(graph, start):
    if start not in graph:
        raise ValueError(f'seed absent 0x{start:04X}')
    parents = {start: None}
    queue = deque([start])
    while queue:
        pc = queue.popleft()
        for target in graph[pc]:
            if target not in parents:
                parents[target] = pc
                queue.append(target)
    return parents


def path(parents, target):
    if target not in parents:
        return None
    trace = []
    while target is not None:
        trace.append(f'0x{target:04X}')
        target = parents[target]
    return trace[::-1]


def inspect(hex_data, listing_text):
    baseline = audit(hex_data)
    memory = parse_intel_hex(hex_data)
    nodes, graph, tables = build_graph(memory, listing_text)
    results = {}
    for seed in SEEDS:
        parents = reach(graph, seed)
        results[f'0x{seed:04X}'] = {
            'reachable_instruction_count': len(parents),
            'candidate_write_paths': {f'0x{t:04X}': path(parents, t) for t in TARGETS},
        }
    return {
        'stock_hex_sha256': baseline['stock_hex_sha256'],
        'verified_cached_instruction_count': len(nodes),
        'indexed_dispatch_tables': {f'0x{pc:04X}': [f'0x{t:04X}' for t in targets]
                                    for pc, targets in tables.items()},
        'seeds': results,
        'interpretation': 'A conservative overapproximate standard-8051 control-flow graph does not link the two candidate dispatcher seeds to startup serial MOVX stores. This is bounded non-reachability, not proof that a vendor USB loader lacks a flash programming path.',
        'limitations': ['0x0043 is a candidate interrupt vector; its USB identity is unconfirmed.',
                        'Conditional branches explore both paths. Calls are context-insensitive.',
                        'Indirect/vendor-specific dispatch outside two verified tables may be missing.',
                        'MOVX physical address space and loader/flash register mapping remain unknown.'],
        'flash_write_or_usb_ack_verified': False,
        'real_device_write_permitted': False,
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--hex', type=Path, default=STOCK)
    parser.add_argument('--listing', type=Path, default=LISTING)
    parser.add_argument('--output', type=Path)
    a = parser.parse_args()
    report = inspect(a.hex.read_bytes(), a.listing.read_text(encoding='utf-8'))
    encoded = json.dumps(report, ensure_ascii=False, indent=2) + '\n'
    if a.output:
        a.output.write_text(encoded, encoding='utf-8')
    else:
        print(encoded)
