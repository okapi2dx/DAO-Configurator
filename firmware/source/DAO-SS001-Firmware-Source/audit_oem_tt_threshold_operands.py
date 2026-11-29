"""Recheck two historical OEM turntable threshold-operand candidates.

Static audit only. It cannot prove that either operand is a user sensitivity
setting or that changing it preserves controller behaviour.
"""

import json

from rom_gate import STOCK, audit, parse_hex


LOCATIONS = (0x19FC, 0x1A9B)


def find_possible_references(image: dict[int, int]) -> dict:
    """Find byte-pattern references, without assuming all HEX bytes are code."""
    references = {}
    for destination in (0x19F2, 0x1A95):
        matches = []
        for address in image:
            if (image.get(address) in (0x02, 0x12)
                    and image.get(address + 1) == destination >> 8
                    and image.get(address + 2) == destination & 0xFF):
                matches.append({
                    "address": f"0x{address:04X}",
                    "opcode": "LCALL" if image[address] == 0x12 else "LJMP",
                })
        references[f"0x{destination:04X}"] = sorted(matches, key=lambda x: x["address"])
    bit_accesses = []
    # Only one- and two-byte-known opcode prefixes. These are *candidates*:
    # a linear byte search cannot distinguish code, operands and embedded data.
    bit_opcodes = {0x10: "JBC", 0x20: "JB", 0x30: "JNB",
                   0x92: "MOV bit,C", 0xA2: "MOV C,bit", 0xB2: "CPL bit",
                   0xC2: "CLR bit", 0xD2: "SETB bit"}
    for address in image:
        opcode = image[address]
        if opcode in bit_opcodes and image.get(address + 1) == 0x30:
            bit_accesses.append({"address": f"0x{address:04X}",
                                 "opcode": bit_opcodes[opcode]})
    return {
        "possible_direct_calls_or_jumps": references,
        "possible_bit_0x30_accesses": sorted(bit_accesses, key=lambda x: x["address"]),
        "disassembly_verified": False,
        "control_flow_verified": False,
    }


def describe_conditional_write(image: dict[int, int], operand: int) -> dict:
    """Recognize a small 8051 JNB/MOV/SJMP/MOV construct by exact bytes."""
    if operand == 0x19FC:
        start = 0x19F2
        expected = bytes.fromhex("78 6E 30 30 04 76 01 80 02 76 02")
    elif operand == 0x1A9B:
        start = 0x1A95
        expected = bytes.fromhex("78 6E 30 30 04 76 02 80 02 76 01")
    else:
        raise ValueError("unknown OEM sequence")
    actual = bytes(image[start + i] for i in range(len(expected)))
    if actual != expected:
        raise ValueError(f"unexpected conditional write at 0x{start:04X}")
    # MOV R0,#6E / JNB bit30,+4 / MOV @R0,#x / SJMP +2 / MOV @R0,#y
    return {
        "sequence_start": f"0x{start:04X}",
        "sequence_bytes": actual.hex(" ").upper(),
        "destination_iram": "0x6E (indirect through R0)",
        "branch_bit": "0x30",
        "bit_set_stores": actual[6],
        "bit_clear_stores": actual[10],
        "both_branches_change_same_destination": True,
    }


def inspect() -> dict:
    baseline = audit(STOCK)
    if not baseline["stock_identical"]:
        raise ValueError("OEM source changed")
    image = parse_hex(STOCK)
    findings = []
    for location in LOCATIONS:
        if image.get(location - 1) != 0x76 or image.get(location) != 0x02:
            raise ValueError(f"unexpected OEM MOV @R0,#02 at 0x{location:04X}")
        findings.append({
            "operand_address": f"0x{location:04X}",
            "opcode_address": f"0x{location - 1:04X}",
            "instruction": "MOV @R0,#0x02",
            "original_bytes": "76 02",
            "context_minus_10_plus_10": " ".join(
                f"{image[a]:02X}" for a in range(location - 10, location + 11)
            ),
            "historical_trial_replacement": "76 01",
            "threshold_semantics_verified": False,
            "caller_and_register_abi_verified": False,
            "conditional_write": describe_conditional_write(image, location),
        })
    return {
        "stock_sha256": baseline["stock_sha256"],
        "source": "work/build_stock_tt_sensitivity_trial.py",
        "findings": findings,
        "candidate_cross_references": find_possible_references(image),
        "candidate_hex_generated": False,
        "hardware_verified": False,
    }


if __name__ == "__main__":
    print(json.dumps(inspect(), ensure_ascii=False, indent=2))
