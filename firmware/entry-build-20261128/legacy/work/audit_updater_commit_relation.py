"""Offline, byte-boundary verified relationship of initial ACK and update UI success."""
from pathlib import Path
import hashlib
import json
import pefile
import re
import subprocess

EXE = Path(r"C:/Users/mroka/Downloads/SS001_v1.23/SS001_v1.23/DAOupdate.exe")
OBJDUMP = Path(r"C:/mingw64/bin/objdump.exe")
EXPECTED_SHA256 = "b84447627cce03c7600d135fc6001c75995f48118928feea74d515c412e23970"

# Each address is the start of an x86 instruction, verified using objdump and PE bytes.
CHECKS = {
    0x403a78: "89 9e a4 05 01 00",  # clear ACK flag once
    0x403ba1: "39 9e a4 05 01 00",  # wait for initial ACK
    0x403ba7: "0f 85 dd 00 00 00",  # ACK -> 403c8a
    0x403bbf: "e8 6c d5 ff ff",     # handshake send
    0x403bc4: "3b c3",              # BOOL comparison
    0x403c7c: "fe 4d de",           # retry counter
    0x403caf: "e8 7c d4 ff ff",     # ChengJun send
    0x403cb8: "c7 45 d0 01 00 00 00",  # sent marker
    0x403d1e: "e8 0d d4 ff ff",     # data block send
    0x403d23: "3b c3",              # BOOL check
    0x403d25: "74 2b",              # failed send -> wait
    0x403d2d: "83 45 d8 08",        # advance host data offset
    0x403d31: "81 c7 20 03 00 00", # advance progress
    0x403d44: "ff 15 a4 98 52 00", # SendMessageA, progress only
    0x403d4a: "81 ff 00 00 19 00", # host progress threshold
    0x403d50: "73 23",              # >= -> completion path
    0x403d52: "80 7d df 01",        # send method for sleep duration
    0x403d64: "39 9e 18 05 01 00", # active flag, loop exit
    0x403d75: "39 9e 14 05 01 00", # optional alternate completion
    0x403d7b: "74 4a",              # skip host counter update
    0x403d7d: "39 9e 08 05 01 00", # host erase flag
    0x403d83: "75 4a",              # erase UI
    0x403d85: "ff 86 40 06 01 00", # update host counter
    0x403d97: "88 84 32 08 05 00 00", # write host buffer byte 0
    0x403dad: "88 8c 32 09 05 00 00", # write host buffer byte 1
    0x403dc0: "88 8c 30 0a 05 00 00", # write host buffer byte 2
    0x403dc7: "39 9e 08 05 01 00", # erase/update branch
    0x403dcd: "74 0d",              # update UI
    0x403dcf: "6a 40",              # erase ok UI
    0x403dd7: "e9 14 fe ff ff",    # common UI path
    0x403ddc: "6a 40",              # Update ok UI
    0x403ddf: "68 ac a6 52 00",    # Update ok string ptr
    0x403de4: "e9 07 fe ff ff",    # common UI path
    0x403bf0: "8b ce",             # shared post-message receiver
    0x403bf2: "e8 f0 58 00 00",   # shared message/display call
    0x403bf7: "6a 01",             # local followup argument
    0x403bf9: "68 f0 03 00 00",   # local followup identifier
    0x403c00: "89 9e 18 05 01 00", # clear active host flag
    0x403c06: "89 9e 08 05 01 00", # clear host state flag
    0x401161: "ff 15 34 92 52 00", # WriteFile
    0x401183: "e8 84 4e 00 00",    # HidD_SetOutputReport fallback
    0x4011c8: "e8 39 4e 00 00",    # HidD_SetFeature
    0x4011a6: "8b c7",              # return host BOOL
    0x4011ea: "8b c7",              # return host BOOL
    0x40361c: "c7 87 a4 05 01 00 01 00 00 00", # RX ACK flag set
    0x4094e7: "8b ff", # shared display helper
    0x4094f2: "85 c0", # optional owner handle
    0x409509: "ff 75 10", # MessageBox argument
    0x409511: "e8 f5 f8 ff ff", # call UI wrapper 408e0b
    0x408e4b: "ff 15 cc 97 52 00", # USER32!MessageBoxA
}


def verify_completion_region(disassembly: str) -> dict:
    """Require complete instruction coverage of the host success UI region.

    The bounded 0x403d75..0x403de9 region has conditional branches, local
    stores and jumps to a separately audited UI path, but no call/receive.
    This does not prove the device has committed any data.
    """
    instructions = {}
    pattern = re.compile(r'^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )*[0-9a-f]{2})\s+([^\r\n]+)$')
    for line in disassembly.splitlines():
        match = pattern.match(line)
        if match:
            va = int(match.group(1), 16)
            if 0x403d75 <= va < 0x403de9:
                if va in instructions:
                    raise AssertionError(f'duplicate completion instruction {va:#x}')
                instructions[va] = (bytes.fromhex(match.group(2)), match.group(3).strip())
    cursor = 0x403d75
    while cursor < 0x403de9:
        assert cursor in instructions, f'completion instruction gap at {cursor:#x}'
        raw, asm = instructions[cursor]
        assert not asm.startswith(('call', 'ret', 'int', 'syscall')), f'unexpected completion execution at {cursor:#x}'
        if asm.startswith('j'):
            assert asm.startswith(('je ', 'jne ', 'jmp ')), f'unexpected completion branch at {cursor:#x}'
            assert re.fullmatch(r'j(?:e|ne|mp)\s+0x[0-9a-f]+', asm), f'indirect completion branch at {cursor:#x}'
            target = int(asm.split()[-1], 16)
            assert target in (0x403dc7, 0x403dcf, 0x403ddc, 0x403bf0), f'unknown completion branch {target:#x}'
        cursor += len(raw)
    assert cursor == 0x403de9
    assert len(instructions) == 25, f'unexpected completion instruction count {len(instructions)}'
    return {'region_start': '0x403d75', 'region_end_exclusive': '0x403de9',
            'instruction_count': len(instructions), 'device_ack_test_in_region': False}


def verify(data: bytes, disassembly: str) -> dict:
    assert hashlib.sha256(data).hexdigest() == EXPECTED_SHA256, "different executable"
    pe = pefile.PE(data=data)
    lines = {}
    for line in disassembly.splitlines():
        match = re.match(r"^\s*([0-9a-f]+):\s+((?:[0-9a-f]{2} )*[0-9a-f]{2})\s+", line)
        if match:
            lines[int(match.group(1), 16)] = bytes.fromhex(match.group(2))
    for va, expected in CHECKS.items():
        raw = bytes.fromhex(expected)
        assert lines.get(va) == raw, f"instruction-boundary mismatch at {va:#x}"
        offset = pe.get_offset_from_rva(va - pe.OPTIONAL_HEADER.ImageBase)
        assert data[offset:offset + len(raw)] == raw, f"PE-byte mismatch at {va:#x}"
    completion_region = verify_completion_region(disassembly)
    # Resolve the actual relative jump destinations rather than assuming the
    # printed branch labels describe the error and completion paths correctly.
    def short_target(va: int, opcode: int) -> int:
        raw = lines[va]
        assert len(raw) == 2 and raw[0] == opcode
        return va + 2 + int.from_bytes(raw[1:], "little", signed=True)

    def near_target(va: int, opcode: bytes) -> int:
        raw = lines[va]
        assert len(raw) == 6 and raw[:2] == opcode
        return va + 6 + int.from_bytes(raw[2:], "little", signed=True)

    assert short_target(0x403D25, 0x74) == 0x403D52, "failed transfer must skip advancement"
    assert short_target(0x403D50, 0x73) == 0x403D75, "progress bound must reach completion branch"
    assert near_target(0x403BA7, bytes.fromhex("0f 85")) == 0x403C8A, "initial handshake gate changed"
    assert short_target(0x403D7B, 0x74) == 0x403DC7, "host counter skip destination changed"
    assert short_target(0x403D83, 0x75) == 0x403DCF, "erase-state destination changed"
    assert short_target(0x403DCD, 0x74) == 0x403DDC, "update-state destination changed"
    for source in (0x403DD7, 0x403DE4):
        raw = lines[source]
        assert len(raw) == 5 and raw[0] == 0xE9
        assert source + 5 + int.from_bytes(raw[1:], "little", signed=True) == 0x403BF0, "common display destination changed"
    call = lines[0x403BF2]
    assert len(call) == 5 and call[0] == 0xE8
    assert 0x403BF2 + 5 + int.from_bytes(call[1:], "little", signed=True) == 0x4094E7, "common message call changed"
    display_call = lines[0x409511]
    assert display_call[0] == 0xE8 and len(display_call) == 5
    assert 0x409511 + 5 + int.from_bytes(display_call[1:], 'little', signed=True) == 0x408E0B
    imports = {imp.address: (module.dll.upper(), imp.name) for module in pe.DIRECTORY_ENTRY_IMPORT for imp in module.imports}
    assert imports[0x5297CC] == (b'USER32.DLL', b'MessageBoxA'), "MessageBox import identity changed"
    for addr, string in [(0x52A6AC, b"Update ok\0"), (0x52A6B8, b"erase ok\0")]:
        offset = pe.get_offset_from_rva(addr - pe.OPTIONAL_HEADER.ImageBase)
        assert data[offset:offset + len(string)] == string
    return {
        "executable_sha256": EXPECTED_SHA256,
        "checked_instruction_count": len(CHECKS),
        "complete_success_region": completion_region,
        "checked_addresses": [hex(va) for va in CHECKS],
        "ack": "RX handler 0x40361c sets object+0x105a4; worker at 0x403ba1 gates transfer on this flag, cleared at 0x403a78.",
        "transfer": "0x403d1e invokes 0x401130; a nonzero host HID/WriteFile BOOL advances source by 8 and progress by 0x320; failure does not advance.",
        "completion": "At progress >= 0x190000, code branches to optional post-processing and 'Update ok'/'erase ok'; it does not branch to an independent readback or checksum in this observed path.",
        "verified_branch_targets": {"failed_host_send": "0x403d52", "host_progress_complete": "0x403d75", "initial_ack_gate": "0x403c8a", "postprocess_skip": "0x403dc7", "erase_display": "0x403dcf", "update_display": "0x403ddc", "common_display": "0x403bf0"},
        "postprocess_scope": "At 0x403d75..0x403de8, state flags control host counter/buffer modification and both success strings flow to 0x403bf0; no device-origin response is read or validated in these verified instructions.",
        "common_display_scope": "Both success strings reach a call at 0x403bf2 targeting 0x4094e7; the following host-state stores clear +0x10518 and +0x10508. The callee's semantics and any device-side completion remain unverified.",
        "common_display_callee": "0x4094e7 calls 0x408e0b, which invokes USER32.dll!MessageBoxA at IAT 0x5297cc. This checked display path is host UI; the device's actual flash completion is unverified.",
        "nominal_count": {"progress_limit": 0x190000, "step": 0x320, "blocks": 0x190000 // 0x320, "bytes_per_block": 8, "data_bytes": (0x190000 // 0x320) * 8},
        "meaning": "ACK is an initial host-side response match, while 'Update ok' signifies host send loop progress and host API acceptance, not demonstrated flash persistence/verification.",
        "not_established": ["per-block RX ACK", "on-device flash erase/write completion", "readback or CRC comparison", "write-protected memory boundaries", "power-cycle persistence"],
        "device_io": False,
    }


def main():
    data = EXE.read_bytes()
    dis = subprocess.check_output([str(OBJDUMP), "-d", "-Mintel", "--insn-width=16", "--start-address=0x401130", "--stop-address=0x403de9", str(EXE)], text=True)
    dis += subprocess.check_output([str(OBJDUMP), "-d", "-Mintel", "--insn-width=16", "--start-address=0x408e0b", "--stop-address=0x408e52", str(EXE)], text=True)
    dis += subprocess.check_output([str(OBJDUMP), "-d", "-Mintel", "--insn-width=16", "--start-address=0x4094e7", "--stop-address=0x40951c", str(EXE)], text=True)
    result = verify(data, dis)
    target = Path("outputs/DAOupdate-commit-relation-evidence.json")
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"PASS: {len(CHECKS)} bounded instruction checks; host ACK vs UI success traced; no hardware I/O")


if __name__ == "__main__":
    main()
