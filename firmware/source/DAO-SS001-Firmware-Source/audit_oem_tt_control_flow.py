"""Bounded stock-8051 control-flow cross references for TT candidates.

Uses independently cached instruction boundaries checked against OEM HEX.
The graph is context-insensitive and excludes vendor/indirect instruction flows.
"""

import json
import sys

from rom_gate import STOCK, audit, parse_hex

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent / "work"))
from audit_stock_usb_dispatch_reachability import LISTING, build_graph, reach, path


TT_BRANCHES = (0x19F2, 0x1A95)
SENSOR_IRQ = 0x19A8


def inspect():
    if not audit(STOCK)["stock_identical"]:
        raise ValueError("OEM stock changed")
    image = parse_hex(STOCK)
    nodes, graph, _ = build_graph(image, LISTING.read_text(encoding="utf-8"))
    predecessors = {pc: [] for pc in graph}
    for parent, targets in graph.items():
        for target in targets:
            predecessors[target].append(parent)
    seen = reach(graph, SENSOR_IRQ)
    branches = {}
    for pc in TT_BRANCHES:
        if nodes[pc]["bytes"] != "78 6e":
            raise ValueError(f"TT candidate signature changed: 0x{pc:04X}")
        branches[f"0x{pc:04X}"] = {
            "sensor_irq_path": path(seen, pc),
            "incoming_instruction_addresses": [f"0x{p:04X}" for p in sorted(predecessors[pc])],
        }
    bit_writes = []
    for pc in sorted(seen):
        d = nodes[pc]
        b = bytes.fromhex(d["bytes"])
        if len(b) >= 2 and b[1] == 0x30 and b[0] in (0x92, 0xB2, 0xC2, 0xD2):
            bit_writes.append({"pc": f"0x{pc:04X}", "bytes": d["bytes"]})
    # Same local sensor handler loads R0 with 0x6E and reads via MOV A,@R0.
    # This proves an immediate syntactic data flow in its sequential block,
    # without extrapolating across register-bank changes or nested calls.
    iram_reads = []
    for start, read in ((0x1A05, 0x1A07), (0x19F2, 0x19F4)):
        if nodes[start]["bytes"] != "78 6e":
            raise ValueError(f"IRAM pointer pattern changed: 0x{start:04X}")
        if start == 0x1A05:
            if nodes[read]["bytes"] != "e6" or read not in graph[start]:
                raise ValueError("expected MOV A,@R0 immediate consumer missing")
            iram_reads.append({"pointer_load": f"0x{start:04X}",
                               "consumer": f"0x{read:04X}",
                               "operation": "MOV A,@R0", "iram": "0x6E"})
    # Explicitly verify the two opposite-direction subtraction chains.
    # MOV A,@R0 samples 0x6E. A later SUBB compares it against the
    # incremented 0x6D counter (or vice versa). No user-facing mapping yet.
    compare_sequences = (
        (0x1A05, "78 6e e6 ff 18 06 e6 c3 9f 50 03", "0x6D - 0x6E"),
        (0x1AA4, "78 6d 76 00 08 e6 ff 78 6a 06 e6 c3 9f 40 6c", "incremented 0x6A - 0x6E"),
    )
    comparisons = []
    for start, expected_hex, operation in compare_sequences:
        expected = bytes.fromhex(expected_hex)
        actual = bytes(image.get(start + offset, 0) for offset in range(len(expected)))
        if actual != expected or start not in seen:
            raise ValueError(f"OEM compare sequence changed at 0x{start:04X}")
        comparisons.append({"start": f"0x{start:04X}",
                            "bytes": expected_hex, "candidate_subtraction": operation})
    # Both comparisons branch into the same sensor-handler continuation.
    # The two paths differ in branch polarity and which counter is incremented.
    branch_checks = (
        (0x1A0E, "50 03", 0x1A13, 0x1A10, "JNC", "0x6D >= 0x6E"),
        (0x1AB1, "40 6c", 0x1B1F, 0x1AB3, "JC", "0x6A < 0x6E"),
    )
    comparison_branches = []
    for pc, signature, taken, fallthrough, mnemonic, unsigned_condition in branch_checks:
        if nodes[pc]["bytes"] != signature or set(graph[pc]) != {taken, fallthrough}:
            raise ValueError(f"OEM conditional branch changed at 0x{pc:04X}")
        comparison_branches.append({
            "pc": f"0x{pc:04X}", "instruction": mnemonic,
            "unsigned_condition": unsigned_condition,
            "taken": f"0x{taken:04X}", "fallthrough": f"0x{fallthrough:04X}",
        })
    if nodes[0x1A10]["bytes"] != "02 1b 1f" or 0x1B1F not in graph[0x1A10]:
        raise ValueError("OEM shared continuation jump changed")
    # The successful compare paths update the same indirect output byte.
    # These are still candidate TT output states: 0x86 and 0x85 inputs
    # have not been assigned stable hardware meaning.
    output_sequences = (
        (0x1A13, "a6 17 78 86 e6 ff 70 05 78 8b 06", "increment 0x8B on 0x86 == 0"),
        (0x1AB3, "a6 17 78 86 e6 ff 70 05 78 8b 16", "decrement 0x8B on 0x86 == 0"),
        (0x1A24, "78 8b 76 7f", "set 0x8B to 0x7F on 0x86 == 1"),
        (0x1AC4, "78 8b 76 80", "set 0x8B to 0x80 on 0x86 == 1"),
    )
    output_writes = []
    for pc, signature, observation in output_sequences:
        expected = bytes.fromhex(signature)
        if bytes(image.get(pc + offset, 0) for offset in range(len(expected))) != expected:
            raise ValueError(f"OEM output-state sequence changed at 0x{pc:04X}")
        output_writes.append({"pc": f"0x{pc:04X}", "observation": observation})
    # Preserve all three 0x86 paths. The value 2 reverses the 0x8B
    # direction; therefore changing only its 0/1 branch would regress OEM.
    mode_paths = (
        (0x1A19, "70 05", 0x1A20, 0x1A1B),
        (0x1A21, "b4 01 06", 0x1A2A, 0x1A24),
        (0x1A2B, "b4 02 03", 0x1A31, 0x1A2E),
        (0x1AB9, "70 05", 0x1AC0, 0x1ABB),
        (0x1AC1, "b4 01 06", 0x1ACA, 0x1AC4),
        (0x1ACB, "b4 02 03", 0x1AD1, 0x1ACE),
    )
    for pc, signature, taken, fallthrough in mode_paths:
        if nodes[pc]["bytes"] != signature or set(graph[pc]) != {taken, fallthrough}:
            raise ValueError(f"OEM 0x86 mode branch changed at 0x{pc:04X}")
    init_sequences = (
        (0x2F83, "78 86 f6", "0x86"),
        (0x2F8B, "78 85 f6", "0x85"),
        (0x2FA3, "78 8b f6", "0x8B"),
        (0x2CEE, "78 8b 76 00", "0x8B"),
    )
    for pc, signature, _ in init_sequences:
        expected = bytes.fromhex(signature)
        if bytes(image.get(pc + i, 0) for i in range(len(expected))) != expected:
            raise ValueError(f"OEM state reset changed at 0x{pc:04X}")
    # A stock transmit path consumes the TT accumulator at IRAM 0x8B.
    # The 0x326A call is conditioned by USB-mode related state, so this
    # establishes a potential HID-report data path, not bus-level proof.
    transmit_sequences = (
        (0x326A, "12 36 0e"),
        (0x360E, "78 8b e6 90 ff dc f0"),
    )
    for pc, signature in transmit_sequences:
        expected = bytes.fromhex(signature)
        if bytes(image.get(pc + i, 0) for i in range(len(expected))) != expected:
            raise ValueError(f"OEM TT transmit path changed at 0x{pc:04X}")
    if 0x360E not in graph[0x326A]:
        raise ValueError("OEM TT transmit call edge missing")
    # The non-mode-2 packet is precisely five FIFO writes with TT value
    # as its first byte. The two subsequent bytes are sourced from 0x92/0x93.
    normal_fifo = "78 8b e6 90 ff dc f0 e4 f0 78 92 e6 f0 78 93 e6 f0 e4 f0 22"
    expected_normal = bytes.fromhex(normal_fifo)
    if bytes(image.get(0x360E + i, 0) for i in range(len(expected_normal))) != expected_normal:
        raise ValueError("OEM normal FIFO packet changed")
    normal_fifo_writes = [pc for pc in range(0x360E, 0x3622)
                          if pc in nodes and nodes[pc]["bytes"] == "f0"]
    if len(normal_fifo_writes) != 5:
        raise ValueError("OEM normal FIFO length changed")
    # Stock's mode 2 takes the other transmit routine and uses a
    # different completion length. The mode-2 branch skips 0x360E.
    usb_mode_sequences = (
        (0x325C, "78 86 e6 b4 02 08"),
        (0x3262, "12 22 7f"),
        (0x3265, "75 fa 31"),
        (0x326D, "75 fa 05"),
    )
    for pc, signature in usb_mode_sequences:
        expected = bytes.fromhex(signature)
        if bytes(image.get(pc + i, 0) for i in range(len(expected))) != expected:
            raise ValueError(f"OEM transmit mode selection changed at 0x{pc:04X}")
    if set(graph[0x325F]) != {0x3262, 0x326A}:
        raise ValueError("OEM transmit mode branch changed")
    # Inspect only the known straight-line FIFO prefix of mode 2.
    # Its report starts with literal 0x01, while the other route starts
    # with the TT accumulator. These are incompatible packet layouts.
    mode2_fifo_prefix = (
        (0x22F5, "90 ff dc"), (0x22F8, "74 01"),
        (0x22FA, "f0"), (0x22FB, "e4"), (0x22FC, "f0"),
        (0x22FD, "78 92"), (0x22FF, "e6"), (0x2300, "f0"),
    )
    for pc, signature in mode2_fifo_prefix:
        if nodes[pc]["bytes"] != signature:
            raise ValueError(f"OEM mode 2 FIFO prefix changed at 0x{pc:04X}")
    # Subsequent bytes are sourced from 0xAA, 0xA8 and direct RAM 0x2F,
    # 0x30, 0x2D, 0x2E. Keep this as byte-level evidence only.
    mode2_fifo_followup = "78 aa e6 f0 78 a8 e6 f0 e4 f0 e5 2f f0 e5 30 f0 e5 2d f0 e5 2e f0"
    expected_followup = bytes.fromhex(mode2_fifo_followup)
    if bytes(image.get(0x2301 + i, 0) for i in range(len(expected_followup))) != expected_followup:
        raise ValueError("OEM mode 2 FIFO followup changed")
    # Another twelve FIFO bytes come from fixed direct-RAM locations.
    # They are not yet mapped to any Configurator setting.
    mode2_direct_sources = (0x33, 0x31, 0x34, 0x32, 0x39, 0x3A,
                            0x3B, 0x3C, 0x35, 0x36, 0x37, 0x38)
    expected_direct_writes = b"".join(bytes((0xE5, address, 0xF0))
                                      for address in mode2_direct_sources)
    if bytes(image.get(0x231C + i, 0) for i in range(len(expected_direct_writes))) != expected_direct_writes:
        raise ValueError("OEM mode 2 direct-RAM FIFO block changed")
    # The mode-2 tail is a fixed sequence of FIFO writes ending at RET.
    # This accounts for the stock 0x31-byte output without assigning
    # undocumented semantics to these literal fields.
    mode2_tail = "e4 f0 f0 f0 74 03 f0 74 ef f0 74 14 f0 e4 f0 f0 f0 f0 74 23 f0 74 03 f0 74 77 f0 74 01 f0 e4 f0 74 02 f0 e4 f0 74 02 f0 e4 f0 74 02 f0 e4 f0 74 02 f0 e4 f0 22"
    tail_bytes = bytes.fromhex(mode2_tail)
    if bytes(image.get(0x2340 + i, 0) for i in range(len(tail_bytes))) != tail_bytes:
        raise ValueError("OEM mode 2 FIFO tail changed")
    # Count actual MOVX @DPTR,A instruction boundaries, not raw 0xF0
    # bytes in arbitrary instruction operands.
    mode2_fifo_writes = [pc for pc in range(0x22F5, 0x2374)
                         if pc in nodes and nodes[pc]["bytes"] == "f0"]
    if len(mode2_fifo_writes) != 0x31:
        raise ValueError("OEM mode 2 FIFO byte count diverged from 0xFA")
    return {
        "source": "verified cached stock instruction boundaries and standard-8051 graph",
        "sensor_irq": f"0x{SENSOR_IRQ:04X}",
        "branches": branches,
        "reachable_bit_0x30_write_forms": bit_writes,
        "local_iram_0x6e_consumers": iram_reads,
        "local_comparison_sequences": comparisons,
        "comparison_branches": comparison_branches,
        "shared_continuation": "0x1B1F",
        "candidate_output_state_writes": output_writes,
        "mode_0x86_conditional_paths": [f"0x{pc:04X}" for pc, *_ in mode_paths],
        "state_reset_sites": [{"pc": f"0x{pc:04X}", "iram": addr}
                              for pc, _, addr in init_sequences],
        "tt_transmit_candidate": {
            "caller": "0x326A", "routine": "0x360E", "source_iram": "0x8B",
            "write_movx_register": "0xFFDC", "physical_usb_verified": False,
        },
        "normal_fifo_packet": {
            "length": len(normal_fifo_writes),
            "bytes": ["IRAM 0x8B", "0x00", "IRAM 0x92", "IRAM 0x93", "0x00"],
            "hardware_verified": False,
        },
        "usb_report_mode_paths": {
            "iram_0x86_equals_2": {"routine": "0x227F", "length_register_0xFA": 0x31},
            "iram_0x86_other_values": {"routine": "0x360E", "length_register_0xFA": 0x05},
            "hardware_verified": False,
        },
        "mode2_fifo_prefix": {
            "routine": "0x227F", "fifo_register": "0xFFDC",
            "first_byte": "constant 0x01", "second_byte": "constant 0x00",
            "third_byte": "IRAM 0x92", "hardware_verified": False,
        },
        "mode2_fifo_followup": {
            "start": "0x2301", "iram_indirect": ["0xAA", "0xA8"],
            "iram_direct": ["0x2F", "0x30", "0x2D", "0x2E"],
            "hardware_verified": False,
        },
        "mode2_fifo_direct_block": {
            "start": "0x231C", "iram_direct": [f"0x{address:02X}" for address in mode2_direct_sources],
            "hardware_verified": False,
        },
        "mode2_fifo_tail": {"start": "0x2340", "return_pc": "0x2374", "hardware_verified": False},
        "mode2_fifo_write_count": len(mode2_fifo_writes),
        "hardware_verified": False,
        "indirect_vendor_flow_verified": False,
    }


if __name__ == "__main__":
    print(json.dumps(inspect(), indent=2))
