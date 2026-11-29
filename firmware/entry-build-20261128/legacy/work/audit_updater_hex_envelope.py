"""Compare the OEM Intel HEX address coverage to the observed host send loop, offline."""
import hashlib
import json
from pathlib import Path

from audit_updater_commit_relation import EXE, EXPECTED_SHA256

ROOT = Path(__file__).resolve().parents[1]
HEX = ROOT.parent / 'SS001_v1.23_stock.hex'
SEND_BLOCK_BYTES = 8
SEND_PROGRESS_STEP = 0x320
SEND_PROGRESS_LIMIT = 0x190000


def parse_hex(lines):
    image = {}
    upper = 0
    eof = False
    records = 0
    for line in lines:
        if not line.strip():
            continue
        if eof or not line.startswith(':'):
            raise ValueError('record after EOF or missing colon')
        raw = bytes.fromhex(line[1:].strip())
        if len(raw) < 5 or len(raw) != raw[0] + 5 or sum(raw) % 256:
            raise ValueError('bad Intel HEX record/checksum')
        length, address, kind = raw[0], int.from_bytes(raw[1:3], 'big'), raw[3]
        payload = raw[4:-1]
        records += 1
        if kind == 0:
            if address + length > 0x10000:
                raise ValueError('record crosses 64KiB segment')
            for i, value in enumerate(payload):
                key = upper + address + i
                if key in image and image[key] != value:
                    raise ValueError('conflicting HEX overlap')
                image[key] = value
        elif kind == 1:
            if length or address:
                raise ValueError('invalid EOF')
            eof = True
        elif kind == 2:
            if length != 2 or address:
                raise ValueError('invalid extended segment')
            upper = int.from_bytes(payload, 'big') << 4
        elif kind == 4:
            if length != 2 or address:
                raise ValueError('invalid extended linear')
            upper = int.from_bytes(payload, 'big') << 16
        elif kind in (3, 5):
            if length != 4 or address:
                raise ValueError('invalid entry point record')
        else:
            raise ValueError('unsupported record type')
    if not eof or not image:
        raise ValueError('missing EOF or data')
    return image, records


def audit():
    assert hashlib.sha256(EXE.read_bytes()).hexdigest() == EXPECTED_SHA256
    image, record_count = parse_hex(HEX.read_text(encoding='ascii').splitlines())
    blocks = SEND_PROGRESS_LIMIT // SEND_PROGRESS_STEP
    assert blocks * SEND_PROGRESS_STEP == SEND_PROGRESS_LIMIT
    nominal_bytes = blocks * SEND_BLOCK_BYTES
    in_window = {addr: value for addr, value in image.items() if addr < nominal_bytes}
    outside = sorted(addr for addr in image if addr >= nominal_bytes)
    padded = bytearray([0xFF] * nominal_bytes)
    for addr, value in in_window.items():
        padded[addr] = value
    return {
        'updater_sha256': EXPECTED_SHA256,
        'hex_sha256': hashlib.sha256(HEX.read_bytes()).hexdigest(),
        'hex_record_count': record_count,
        'unique_hex_data_bytes': len(image),
        'hex_min_address': min(image),
        'hex_max_address': max(image),
        'host_nominal_blocks': blocks,
        'host_nominal_bytes': nominal_bytes,
        'hex_data_bytes_inside_host_window': len(in_window),
        'hex_data_bytes_outside_host_window': len(outside),
        'first_outside_address': outside[0] if outside else None,
        'ff_padded_window_sha256': hashlib.sha256(padded).hexdigest(),
        'ff_padded_window_gap_bytes': nominal_bytes - len(in_window),
        'limits': [
            'The host loop addresses a buffer populated by its parser and conditional mutations; this padded image is a model, not captured USB bytes.',
            'Host progress is not flash completion, memory map proof or readback verification.',
            'No USB I/O, updater execution or firmware writing performed.',
        ],
    }


if __name__ == '__main__':
    result = audit()
    target = ROOT / 'outputs' / 'DAOupdate-hex-transfer-envelope.json'
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
    print('PASS:', result['unique_hex_data_bytes'], 'HEX data bytes;', result['host_nominal_blocks'], 'nominal host blocks')
