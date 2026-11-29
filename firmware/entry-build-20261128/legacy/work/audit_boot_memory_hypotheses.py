"""Offline-only stock HEX evidence audit. Never issues USB or programming commands."""
import argparse
import hashlib
import json
from pathlib import Path

EXPECTED_SHA256 = 'fdfa6ab7abd55a7370a438dc9571b266aad1783882858ec94b3f6f1cd9454d3c'
PATTERNS = {
    0x0000: '02 37 05',           # reset LJMP
    0x237B: '12 1B 37',           # startup LCALL
    0x1B70: '02 1C 7D',           # conditional branch destination
    0x1C7D: ('75 AF 10 E4 F5 1E F5 1F 43 8F 01 85 1F 82 '
             '85 1E 83 E4 93 F0 05 1F E5 1F 70 02 05 1E '
             'C3 E5 1E 94 40 40 E5 75 AF 80 7B C8 DB FE 22'),
    0x3FF0: 'FF FF FF FF 41 79 6C 77 69 6E',
    0x1814: ('78 86 E6 B4 02 12 75 46 00 75 47 5B '
             '75 56 FF 75 57 04 75 58 A6 02 19 9E'),
}


def parse_intel_hex(data: bytes):
    memory = {}
    base = 0
    ended = False
    for line_no, raw in enumerate(data.decode('ascii').splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if ended or not line.startswith(':'):
            raise ValueError(f'line {line_no}: data after EOF or invalid prefix')
        row = bytes.fromhex(line[1:])
        if len(row) < 5 or len(row) != row[0] + 5 or sum(row) & 255:
            raise ValueError(f'line {line_no}: record length/checksum invalid')
        address = (row[1] << 8) | row[2]
        kind, payload = row[3], row[4:-1]
        if kind == 0:
            for offset, value in enumerate(payload):
                absolute = base + address + offset
                if absolute in memory:
                    raise ValueError(f'line {line_no}: overlapping address {absolute:#x}')
                memory[absolute] = value
        elif kind == 1 and address == 0 and not payload:
            ended = True
        elif kind == 4 and address == 0 and len(payload) == 2:
            base = int.from_bytes(payload, 'big') << 16
        else:
            raise ValueError(f'line {line_no}: unsupported record type {kind}')
    if not ended:
        raise ValueError('missing EOF record')
    return memory


def audit(data: bytes, expected_sha256=EXPECTED_SHA256):
    sha = hashlib.sha256(data).hexdigest()
    if sha != expected_sha256:
        raise ValueError(f'stock source SHA-256 mismatch: {sha}')
    memory = parse_intel_hex(data)
    verified = []
    for address, encoded in PATTERNS.items():
        expected = bytes.fromhex(encoded)
        actual = [memory.get(address + offset) for offset in range(len(expected))]
        if actual != list(expected):
            raise ValueError(f'pattern mismatch at {address:#06x}')
        verified.append({'address': f'0x{address:04X}', 'length': len(expected)})
    bounds = sorted(memory)
    runs = []
    start = end = bounds[0]
    for address in bounds[1:]:
        if address != end + 1:
            runs.append([f'0x{start:04X}', f'0x{end:04X}'])
            start = address
        end = address
    runs.append([f'0x{start:04X}', f'0x{end:04X}'])
    return {
        'stock_hex_sha256': sha, 'explicit_bytes': len(memory), 'explicit_ranges': runs,
        'verified_code_patterns': verified,
        'observations': [
            'Reset vector LJMP 0x3705; startup LCALL 0x1B37.',
            'Conditional path LJMP 0x1C7D; AF writes 0x10 then 0x80.',
            'Loop uses MOVC A,@A+DPTR followed by MOVX @DPTR,A.',
            '0x3FF0..0x3FF9 contains stock data and is not free padding.',
            '0x1814 branch selects a 91-byte candidate descriptor at 0x04A6.'
        ],
        '8051_family_hypotheses': [
            'MOVC fetches code space; vendor MOVX target might be external RAM, mapped flash controller, or another peripheral.',
            'AF/8F register effects and 0x4000 loop bound require MP01006B-specific documentation.',
            'An independent boot ROM or protected flash partition is possible but not demonstrated.'
        ],
        'hardware_safe_write_range': None,
        'loader_command': None,
        'firmware_flash_approved': False,
        'limitations': 'Stock HEX is a file, not a physical readback. No real EEPROM, loader, or boot memory map verified.'
    }


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('stock_hex', type=Path)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    result = audit(args.stock_hex.read_bytes())
    output = json.dumps(result, indent=2, ensure_ascii=False) + '\n'
    if args.output:
        args.output.write_text(output, encoding='utf-8')
    else:
        print(output)
