"""Build a PC-only EEPROM layout candidate. Never accesses a device.

The layout is a design choice, not a qualified board map. Tail data must be
provided explicitly; never replace a physical backup with stock HEX padding.
"""
import hashlib
import argparse
import json
from pathlib import Path
from audit_updater_hex_envelope import parse_hex

CAPACITY=0x4000
CODE_LIMIT=0x3f40
SLOTS=(0x3f40,0x3f80)
TAIL=0x3fc0


def build_image(code, tail, *, settings_pages=None):
    if not isinstance(code,dict) or not code:
        raise ValueError('explicit firmware byte map required')
    if any(type(a) is not int or not 0 <= a < CODE_LIMIT or
           type(v) is not int or not 0 <= v <= 255 for a,v in code.items()):
        raise ValueError('firmware overlaps reserved EEPROM region or has invalid bytes')
    if 0 not in code:
        raise ValueError('firmware reset entry missing')
    if type(tail) is not bytes or len(tail)!=64:
        raise ValueError('explicit 64-byte reserved tail required')
    if settings_pages is None:
        settings_pages=(b'\xff'*64,b'\xff'*64)
    if type(settings_pages) is not tuple or len(settings_pages)!=2 or any(
            type(p) is not bytes or len(p)!=64 for p in settings_pages):
        raise ValueError('two complete 64-byte settings pages required')
    image=bytearray(b'\xff'*CAPACITY)
    for a,v in code.items():image[a]=v
    for offset,page in zip(SLOTS,settings_pages):image[offset:offset+64]=page
    image[TAIL:]=tail
    result=bytes(image)
    manifest={'design':'AT24C128 EEPROM-backed firmware and six-setting journal',
              'capacity_bytes':CAPACITY,'code_end_exclusive':max(code)+1,
              'code_limit_exclusive':CODE_LIMIT,'code_headroom_bytes':CODE_LIMIT-max(code)-1,
              'settings_pages':list(SLOTS),'settings_record_bytes_per_page':16,
              'reserved_tail_start':TAIL,'reserved_tail_sha256':hashlib.sha256(tail).hexdigest(),
              'settings_pages_sha256':[hashlib.sha256(p).hexdigest() for p in settings_pages],
              'image_sha256':hashlib.sha256(result).hexdigest(),
              'observed_stock_serial_marker_matches':tail[0x34:0x3a]==b'Aylwin',
              'hardware_flash_approved':False,'physical_storage_map_qualified':False,
              'limits':['EEPROM storage is the user-selected architecture, not a measured boot map.',
                        'Layout and 64-byte page separation are design assumptions pending board qualification.',
                        'Tail and settings bytes are supplied; provenance must be established separately.',
                        'No loader/USB protocol, physical persistence or safe flashing is certified.']}
    return result,manifest


def encode_hex(image):
    """Emit every EEPROM byte, including FF, with deterministic 16-byte records."""
    if type(image) is not bytes or len(image) != CAPACITY:
        raise ValueError('complete 16384-byte EEPROM image required')
    lines=[]
    for address in range(0,CAPACITY,16):
        record=bytes((16,address >> 8,address & 255,0))+image[address:address+16]
        lines.append(':'+(record+bytes((-sum(record) & 255,))).hex().upper())
    return '\n'.join(lines+[':00000001FF'])+'\n'


def build_package(firmware_hex, template_image, template_description, output_directory):
    """Local files only. Preserve both full settings pages and the reserved tail."""
    if not isinstance(template_description,str) or not template_description.strip():
        raise ValueError('explicit template provenance description required')
    firmware_hex=Path(firmware_hex)
    template_image=Path(template_image)
    output_directory=Path(output_directory)
    if output_directory.exists():
        raise ValueError('output directory must be new; existing artifacts are not overwritten')
    firmware_bytes=firmware_hex.read_bytes()
    template=template_image.read_bytes()
    if len(template)!=CAPACITY:
        raise ValueError('explicit complete 16384-byte template required; no implicit padding')
    code,_=parse_hex(firmware_bytes.decode('ascii').splitlines())
    image,manifest=build_image(code,template[TAIL:],settings_pages=tuple(
        template[a:a+64] for a in SLOTS))
    encoded=encode_hex(image)
    decoded,_=parse_hex(encoded.splitlines())
    if decoded!=dict(enumerate(image)):
        raise ValueError('generated HEX does not reproduce the complete image')
    if image[CODE_LIMIT:]!=template[CODE_LIMIT:]:
        raise ValueError('reserved settings/tail region changed')
    manifest.update({
        'status':'OFFLINE_ONLY_NOT_FOR_FLASHING',
        'firmware_source':str(firmware_hex.resolve()),
        'firmware_sha256':hashlib.sha256(firmware_bytes).hexdigest(),
        'template_source':str(template_image.resolve()),
        'template_sha256':hashlib.sha256(template).hexdigest(),
        'template_provenance':template_description.strip(),
        'template_is_verified_physical_backup':False,
        'settings_policy':'preserve both complete 64-byte pages from explicit template',
        'hex_sha256':hashlib.sha256(encoded.encode('ascii')).hexdigest(),
        'hex_explicit_bytes':len(decoded),
        'hex_roundtrip_verified':True,
        'reserved_region_preserved_bytes':CAPACITY-CODE_LIMIT,
        'hardware_io':False,
    })
    output_directory.mkdir(parents=True,exist_ok=False)
    (output_directory/'PC_ONLY_at24c128.bin').write_bytes(image)
    (output_directory/'PC_ONLY_at24c128.hex').write_text(encoded,encoding='ascii',newline='\n')
    (output_directory/'manifest.json').write_text(
        json.dumps(manifest,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    return manifest


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--firmware-hex',required=True,type=Path)
    parser.add_argument('--template-image',required=True,type=Path)
    parser.add_argument('--template-description',required=True)
    parser.add_argument('--output-directory',required=True,type=Path)
    args=parser.parse_args()
    try:
        report=build_package(args.firmware_hex,args.template_image,
                             args.template_description,args.output_directory)
    except (ValueError,OSError,UnicodeError) as error:
        parser.error(str(error))
    print('PASS: complete HEX roundtrip:',report['hex_explicit_bytes'],
          'bytes; preserved settings/tail:',report['reserved_region_preserved_bytes'],
          'bytes; OFFLINE ONLY, hardware flash remains blocked')


if __name__=='__main__':main()
