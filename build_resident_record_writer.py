"""Place the verified EEPROM commit in both bypassed OEM axis routines."""

import sys
from pathlib import Path

from build_page81_timing_probe import build_page81_timing_probe
from build_quadrature_probe import assemble
from verify_oem_integration import load_hex

WRITER = 0x1A18
AXIS_RANGES = ((0x1A18, 0x1A31), (0x1AB8, 0x1AD1))


def audit_axis_regions(work: Path) -> None:
    sys.path.insert(0, str(work))
    try:
        from audit_stock_usb_dispatch_reachability import build_graph, LISTING
        stock = load_hex(Path(__file__).with_name('SS001_v1.23_stock.hex'))
        nodes, graph, _ = build_graph(stock, LISTING.read_text(encoding='utf-8'))
    finally:
        sys.path.pop(0)

    # Boundaries are stock instructions. The only incoming edge in each
    # region is the instruction covered by the current three-byte LJMP.
    for start, end in AXIS_RANGES:
        incoming = {(pc, target) for pc, edges in graph.items() for target in edges
                    if start <= target < end and not start <= pc < end}
        if incoming != {(start - 1, start)}:
            raise ValueError(f'additional OEM entry into {start:04x}')
        for pc, node in nodes.items():
            if stock[pc] == 0x90 and node['length'] == 3:
                pointer = stock[pc + 1] * 256 + stock[pc + 2]
                if start <= pointer < end:
                    raise ValueError(f'OEM code data pointer into {start:04x}')


def build_resident_record_writer(work: Path) -> bytes:
    audit_axis_regions(work)
    image = bytearray(build_page81_timing_probe(work))
    for start, end in AXIS_RANGES:
        if image[start - 3:start] != b'\x02' + end.to_bytes(2, 'big'):
            raise ValueError(f'axis jump no longer bypasses {start:04x}')

    # Leave both bypass jumps and their continuation addresses untouched.
    # The entry's completion stub is fixed at 1A25 for the loop tail.
    entry = assemble(0x1A18, """
        e4 12 39 e2 50 @reject
        7e 81 02 1a b8
    reject:
        c3 22
        e9 24 f3 f9 74 a9 02 39 e2  ; 1A25: commit the marker last.
    """)
    loop = assemble(0x1AB8, """
    next:
        09 90 81 80 8e 82 e0
        12 39 e2 50 @reject
        0e be 8e @next
        02 1a 25
    reject:
        c3 22
    """)
    for (start, end), code in zip(AXIS_RANGES, (entry, loop)):
        if len(code) > end - start:
            raise ValueError('writer section exceeds audited OEM region')
        image[start:end] = code.ljust(end - start, b'\xff')
    return bytes(image)

