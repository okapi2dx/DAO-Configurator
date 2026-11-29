"""Read-only, stock-HEX-pinned explicit RAM reference audit for OEM reuse.

The bounded 8051 graph and direct-operand decoder are legacy analysis aids.
Indirect accesses, vendor opcodes, call-context stack usage and IRQ register
banks are not resolved by this report. No USB hardware access or patching.
"""
import hashlib
import json
import sys
from pathlib import Path

from rom_gate import EXPECTED_SHA256, STOCK, audit, parse_hex
from audit_stock_usb_descriptors import inventory

ROOT = Path(__file__).resolve().parent
LEGACY_WORK = ROOT.parent / "work"
sys.path.insert(0, str(LEGACY_WORK))

from audit_stock_usb_dispatch_reachability import LISTING, build_graph, reach
from audit_stock_ep0_metadata import operands

ENTRIES = {
    "usb_irq": 0x2449,
    "sensor_irq": 0x19A8,
    "external_0_irq": 0x0D23,
    "timer_0_irq": 0x2C82,
    "timer_1_irq": 0x35B7,
}
REPORT = ROOT / "build" / "oem-iram-ownership-audit.json"


def trace_unique_dptr(nodes, predecessors, pc, max_steps=512):
    """Find a possible MOVX @DPTR address on one unbranched fallthrough chain.

    Stops on path joins, calls, indirect jumps, unrecognized vendor opcodes,
    and direct writes to DPL/DPH. This is a syntactic candidate only: USB
    peripheral address mapping and interrupt-time DPTR state are not proven.
    """
    offset = 0
    current = pc
    for _ in range(max_steps):
        parents = predecessors.get(current, ())
        if len(parents) != 1:
            return None
        parent = next(iter(parents))
        instruction = nodes[parent]
        raw = bytes.fromhex(instruction["bytes"])
        if parent + instruction["length"] != current:
            return None
        if raw[0] == 0x90:  # MOV DPTR,#immediate
            return ((raw[1] << 8 | raw[2]) + offset) & 0xFFFF, parent, offset
        if raw[0] == 0xA3:  # INC DPTR
            offset += 1
        elif (instruction["flow"] == "call" or raw[0] == 0xA5
              or any(address in (0x82, 0x83) and access == "write"
                     for address, access, _ in operands(raw))):
            return None
        current = parent
    return None


def classify_dynamic_movx(nodes, pc):
    """Describe the verified instructions feeding known dynamic USB MOVX sites.

    These are register-origin observations, not concrete XDATA addresses.
    """
    if pc == 0x29CD and all(nodes.get(a, {}).get("bytes", "").lower() == op
                            for a, op in ((0x29C9, "89 82"), (0x29CB, "8a 83"),
                                          (0x29CD, "e0"))):
        return {"pc": "0x29CD", "kind": "register_loaded_dptr",
                "source": "MOV DPL,R1; MOV DPH,R2; MOVX A,@DPTR",
                "resolved_address": False}
    if pc == 0x29D6 and nodes.get(pc, {}).get("bytes", "").lower() == "e3":
        return {"pc": "0x29D6", "kind": "indirect_r1_with_p2_page",
                "source": "MOVX A,@R1 (upper address depends on P2/hardware)",
                "resolved_address": False}
    return None


def inspect_dynamic_movx_caller(nodes, graph):
    """Record the stock call site and adjacent FIFO transfer instructions.

    The helper's R1/R2 values vary with the caller's current loop state.
    Its byte source remains an unqualified hardware/XDATA address.
    """
    call_sites = sorted(pc for pc, outgoing in graph.items()
                        if nodes[pc]["flow"] == "call" and 0x29C6 in outgoing)
    verified = (call_sites == [0x3070]
                and nodes.get(0x3047, {}).get("bytes", "").lower() == "ab 56"
                and nodes.get(0x3049, {}).get("bytes", "").lower() == "aa 57"
                and nodes.get(0x304B, {}).get("bytes", "").lower() == "a9 58"
                and nodes.get(0x3070, {}).get("bytes", "").lower() == "12 29 c6"
                and nodes.get(0x3073, {}).get("bytes", "").lower() == "90 ff dc"
                and nodes.get(0x3076, {}).get("bytes", "").lower() == "f0"
                and nodes.get(0x307F, {}).get("bytes", "").lower() == "df ef"
                and nodes.get(0x307A, {}).get("bytes", "").lower() == "29"
                and nodes.get(0x307D, {}).get("bytes", "").lower() == "3a"
                and nodes.get(0x3081, {}).get("bytes", "").lower() == "8b 56"
                and nodes.get(0x3083, {}).get("bytes", "").lower() == "f5 57"
                and nodes.get(0x3085, {}).get("bytes", "").lower() == "89 58"
                and 0x3070 in graph.get(0x307F, ()))
    return {
        "call_sites": [f"0x{pc:04X}" for pc in call_sites],
        "transfer_loop_verified": verified,
        "observed_sequence": (
            "CALL 0x29C6; MOV DPTR,#0xFFDC; MOVX @DPTR,A; "
            "DJNZ R7,0x3070" if verified else None
        ),
        "register_source": (
            "R3 <- direct 0x56; R2 <- direct 0x57; R1 <- direct 0x58"
            if verified else None
        ),
        "pointer_progression": (
            "R1:R2 incremented in transfer loop; R3:R2:R1 saved back "
            "to direct 0x56:0x57:0x58 at loop exit" if verified else None
        ),
        "source_address_resolved": False,
        "fifo_hardware_semantics_verified": False,
    }


def inspect_usb_source_pointer_initializers(nodes, graph):
    """Find verified immediate writes to the three-byte USB source pointer.

    This describes literal values only; no physical code/XDATA mapping is assumed.
    """
    sites = []
    for pc, instruction in nodes.items():
        raw = bytes.fromhex(instruction["bytes"])
        if len(raw) != 3 or raw[:2] != b"\x75\x56":
            continue
        following = nodes.get(pc + 3)
        ending = nodes.get(pc + 6)
        if (not following or not ending or
                bytes.fromhex(following["bytes"])[:2] != b"\x75\x57" or
                bytes.fromhex(ending["bytes"])[:2] != b"\x75\x58" or
                pc + 3 not in graph[pc] or pc + 6 not in graph[pc + 3]):
            continue
        second = bytes.fromhex(following["bytes"])
        third = bytes.fromhex(ending["bytes"])
        if len(second) != 3 or len(third) != 3:
            continue
        sites.append({
            "pc": f"0x{pc:04X}",
            "bytes_56_57_58": [raw[2], second[2], third[2]],
            "register_order_source": "direct 0x56 -> R3, 0x57 -> R2, 0x58 -> R1",
        })
    return sorted(sites, key=lambda site: site["pc"])


def summarize_usb_source_pointer_initializers(sites):
    """Group literal pointer bytes without assuming an OEM memory-space ABI."""
    pages = {}
    offsets = set()
    for site in sites:
        high, middle, low = site["bytes_56_57_58"]
        pages[f"0x{high:02X}"] = pages.get(f"0x{high:02X}", 0) + 1
        offsets.add((middle << 8) | low)
    return {
        "literal_high_byte_counts": dict(sorted(pages.items())),
        "unique_low_16_bit_values": len(offsets),
        "minimum_low_16_bit_value": f"0x{min(offsets):04X}" if offsets else None,
        "maximum_low_16_bit_value": f"0x{max(offsets):04X}" if offsets else None,
        "low_16_bit_values_are_physical_addresses": False,
        "note": "Literal values are candidates only; runtime pointer semantics and mapping are unverified.",
    }


def correlate_usb_source_pointers_with_descriptors(sites, memory):
    """Match literal pointer offsets against exact OEM descriptor starts."""
    descriptors = inventory(memory)
    starts = {
        int(item["address"], 16): (kind, item["address"])
        for kind, records in (("device", descriptors["device_descriptors"]),
                              ("hid", descriptors["hid_descriptors"]))
        for item in records
    }
    matches = []
    for site in sites:
        high, middle, low = site["bytes_56_57_58"]
        offset = middle << 8 | low
        if high == 0xFF and offset in starts:
            kind, address = starts[offset]
            matches.append({"initializer_pc": site["pc"],
                            "literal_16_bit_offset": address,
                            "descriptor_kind": kind})
    return {
        "exact_descriptor_start_matches": matches,
        "match_count": len(matches),
        "remaining_initializer_count": len(sites) - len(matches),
        "oem_code_or_data_mapping_confirmed": False,
    }


def classify_usb_pointer_literals(sites, memory):
    """Group OEM pointer literals using descriptor headers at exact offsets.

    HID report descriptor starts are identified only as plausible HID usage
    prefixes. This is a static inventory, not proof of runtime USB routing.
    """
    descriptor_starts = inventory(memory)
    devices = {int(item["address"], 16) for item in descriptor_starts["device_descriptors"]}
    hids = {int(item["address"], 16) for item in descriptor_starts["hid_descriptors"]}
    grouped = {name: [] for name in (
        "device", "configuration_candidate", "string_candidate", "hid",
        "hid_report_candidate", "other")}
    for site in sites:
        high, middle, low = site["bytes_56_57_58"]
        offset = (middle << 8) | low
        first = memory.get(offset)
        second = memory.get(offset + 1)
        if high != 0xFF:
            kind = "other"
        elif offset in devices:
            kind = "device"
        elif offset in hids:
            kind = "hid"
        elif first == 9 and second == 2:
            kind = "configuration_candidate"
        elif first is not None and first >= 2 and first % 2 == 0 and second == 3:
            kind = "string_candidate"
        elif first == 5 and second == 1 and memory.get(offset + 2) in (9,):
            kind = "hid_report_candidate"
        else:
            kind = "other"
        grouped[kind].append({"initializer_pc": site["pc"],
                              "literal_offset": f"0x{offset:04X}"})
    return {
        "groups": grouped,
        "counts": {name: len(records) for name, records in grouped.items()},
        "runtime_descriptor_routing_verified": False,
    }


def inspect_usb_descriptor_pointer_bounds(sites, memory):
    """Check static pointer targets against declared descriptor lengths.

    A readable region is evidence of contiguous stock bytes, not evidence
    of a completed USB transfer or an executable memory-space mapping.
    """
    classified = classify_usb_pointer_literals(sites, memory)["groups"]
    results = []
    for kind, entries in classified.items():
        if kind not in ("device", "configuration_candidate", "string_candidate", "hid"):
            continue
        for entry in entries:
            start = int(entry["literal_offset"], 16)
            if kind == "device":
                declared = memory[start]
            elif kind == "configuration_candidate":
                declared = memory[start + 2] | (memory[start + 3] << 8)
            else:
                declared = memory[start]
            missing = [address for address in range(start, start + declared)
                       if address not in memory]
            descriptors = []
            if kind == "configuration_candidate" and not missing:
                position = start
                limit = start + declared
                interface_endpoint_counts = []
                expected_endpoint_counts = []
                interface_numbers = set()
                while position < limit:
                    length = memory[position]
                    if length < 2 or position + length > limit:
                        break
                    descriptor_type = memory[position + 1]
                    if descriptor_type == 4 and length >= 9:
                        interface_numbers.add(memory[position + 2])
                        expected_endpoint_counts.append(memory[position + 4])
                        interface_endpoint_counts.append(0)
                    elif descriptor_type == 5 and interface_endpoint_counts:
                        interface_endpoint_counts[-1] += 1
                    descriptors.append({"offset": f"0x{position:04X}",
                                        "length": length, "type": descriptor_type})
                    position += length
                structure_complete = position == limit
                interface_layout_consistent = (
                    structure_complete and len(interface_numbers) == memory[start + 4]
                    and expected_endpoint_counts == interface_endpoint_counts
                )
            else:
                structure_complete = None
                interface_layout_consistent = None
            results.append({
                **entry, "kind": kind, "declared_length": declared,
                "all_declared_bytes_present": not missing,
                "first_missing_address": f"0x{missing[0]:04X}" if missing else None,
                "configuration_structure_complete": structure_complete,
                "configuration_interface_layout_consistent": interface_layout_consistent,
                "configuration_descriptors": descriptors,
            })
    return {"records": results, "runtime_transfer_length_verified": False}


def inspect_hid_report_candidate_spans(sites, memory):
    """Compare adjacent report pointer spans with OEM HID length metadata.

    The last report extent is bounded by the next known descriptor. This
    remains a static comparison, without USB runtime route qualification.
    """
    groups = classify_usb_pointer_literals(sites, memory)["groups"]
    candidates = sorted(int(item["literal_offset"], 16)
                        for item in groups["hid_report_candidate"])
    known_starts = sorted({int(item["literal_offset"], 16)
                           for kind, entries in groups.items() if kind != "other"
                           for item in entries})
    hid_lengths = {item["report_descriptor_length"]
                   for item in inventory(memory)["hid_descriptors"]}
    records = []
    for start in candidates:
        end = next((position for position in known_starts if position > start), None)
        span = end - start if end is not None else None
        first_missing = next((position for position in range(start, end)
                              if position not in memory), None) if end is not None else None
        records.append({"start": f"0x{start:04X}",
                        "next_known_descriptor_start": f"0x{end:04X}" if end is not None else None,
                        "adjacent_span_bytes": span,
                        "all_span_bytes_present": first_missing is None if end is not None else None,
                        "first_missing_address": f"0x{first_missing:04X}" if first_missing is not None else None,
                        "span_matches_hid_declared_length":
                            span in hid_lengths if span is not None else None})
    return {"records": records, "runtime_hid_report_routing_verified": False}


def inspect():
    digest = hashlib.sha256(STOCK.read_bytes()).hexdigest()
    if digest != EXPECTED_SHA256 or not audit(STOCK)["stock_identical"]:
        raise ValueError("stock HEX changed")
    memory = parse_hex(STOCK)
    nodes, graph, _ = build_graph(memory, LISTING.read_text(encoding="utf-8"))
    predecessors = {pc: set() for pc in nodes}
    for pc, edges in graph.items():
        for target in edges:
            predecessors[target].add(pc)
    per_irq = {}
    groups = {}
    xdata_groups = {}

    for label, entry in ENTRIES.items():
        reachable = reach(graph, entry)
        reads = set()
        writes = set()
        sfr_reads = set()
        sfr_writes = set()
        xdata_reads = set()
        xdata_writes = set()
        xdata_known_sites = []
        xdata_unknown_sites = []
        xdata_linear_sites = []
        xdata_linear_unresolved_sites = []
        xdata_indirect_ri_sites = []
        for pc in reachable:
            raw = bytes.fromhex(nodes[pc]["bytes"])
            for addr, access, _ in operands(raw):
                target = (reads if access == "read" else writes) if addr < 0x80 else (
                    sfr_reads if access == "read" else sfr_writes
                )
                target.add(addr)
            # Only infer a fixed MOVX address from an immediately preceding
            # verified MOV DPTR,#imm16 with a fallthrough edge. Other MOVX
            # accesses may use modified DPTR or the P2:@Ri address path.
            if raw[0] in (0xE0, 0xF0, 0xE2, 0xE3, 0xF2, 0xF3):
                access = "write" if raw[0] in (0xF0, 0xF2, 0xF3) else "read"
                previous = nodes.get(pc - 3)
                if (raw[0] in (0xE0, 0xF0) and previous
                        and (pc - 3) in reachable and pc in graph[pc - 3]
                        and bytes.fromhex(previous["bytes"])[0] == 0x90):
                    immediate = bytes.fromhex(previous["bytes"])
                    address = (immediate[1] << 8) | immediate[2]
                    (xdata_writes if access == "write" else xdata_reads).add(address)
                    xdata_known_sites.append({
                        "pc": f"0x{pc:04X}", "xdata": f"0x{address:04X}",
                        "access": access,
                    })
                else:
                    xdata_unknown_sites.append(f"0x{pc:04X}")
                if raw[0] in (0xE0, 0xF0):
                    traced = trace_unique_dptr(nodes, predecessors, pc)
                    if traced is None:
                        xdata_linear_unresolved_sites.append(f"0x{pc:04X}")
                    else:
                        address, source, increments = traced
                        xdata_linear_sites.append({
                            "pc": f"0x{pc:04X}",
                            "xdata_candidate": f"0x{address:04X}",
                            "source_mov_dptr_pc": f"0x{source:04X}",
                            "inc_dptr_steps": increments,
                            "access": access,
                        })
                else:
                    xdata_indirect_ri_sites.append({
                        "pc": f"0x{pc:04X}", "access": access,
                        "register": "R0" if raw[0] in (0xE2, 0xF2) else "R1",
                    })
        groups[label] = (reads, writes)
        xdata_groups[label] = (xdata_reads, xdata_writes)
        per_irq[label] = {
            "entry": f"0x{entry:04X}",
            "reachable_verified_instruction_count": len(reachable),
            "explicit_direct_iram_read_addresses": [f"0x{a:02X}" for a in sorted(reads)],
            "explicit_direct_iram_write_addresses": [f"0x{a:02X}" for a in sorted(writes)],
            "explicit_sfr_reads": [f"0x{a:02X}" for a in sorted(sfr_reads)],
            "explicit_sfr_writes": [f"0x{a:02X}" for a in sorted(sfr_writes)],
            "xdata_immediate_dptr_access_sites": sorted(xdata_known_sites, key=lambda s: s["pc"]),
            "xdata_address_unresolved_movx_sites": sorted(xdata_unknown_sites),
            "xdata_immediate_dptr_write_addresses": [f"0x{a:04X}" for a in sorted(xdata_writes)],
            "xdata_immediate_dptr_read_addresses": [f"0x{a:04X}" for a in sorted(xdata_reads)],
            "xdata_unique_fallthrough_dptr_candidates": sorted(xdata_linear_sites, key=lambda s: s["pc"]),
            "xdata_unique_fallthrough_unresolved_movx_dptr_sites": sorted(xdata_linear_unresolved_sites),
            "xdata_indirect_ri_sites": sorted(xdata_indirect_ri_sites, key=lambda s: s["pc"]),
            "xdata_dynamic_register_origin_evidence": [
                evidence for site in sorted(set(xdata_linear_unresolved_sites) |
                                            {s["pc"] for s in xdata_indirect_ri_sites})
                if (evidence := classify_dynamic_movx(nodes, int(site, 16))) is not None
            ],
        }

    usb_read, usb_write = groups["usb_irq"]
    other_read = set().union(*(groups[k][0] for k in ENTRIES if k != "usb_irq"))
    other_write = set().union(*(groups[k][1] for k in ENTRIES if k != "usb_irq"))
    shared_writes = usb_write & other_write
    usb_xdata_read, usb_xdata_write = xdata_groups["usb_irq"]
    other_xdata_write = set().union(*(xdata_groups[k][1] for k in ENTRIES if k != "usb_irq"))
    return {
        "stock_hex_sha256": digest,
        "verified_instruction_boundaries": len(nodes),
        "source_listing_sha256": hashlib.sha256(LISTING.read_bytes()).hexdigest(),
        "graph_entrypoints": per_irq,
        "usb_iram_explicit_write_addresses": [f"0x{a:02X}" for a in sorted(usb_write)],
        "usb_vs_other_irq_explicit_write_intersection": [
            f"0x{a:02X}" for a in sorted(shared_writes)
        ],
        "usb_iram_write_and_other_irq_read_intersection": [
            f"0x{a:02X}" for a in sorted(usb_write & other_read)
        ],
        "other_irq_write_and_usb_read_intersection": [
            f"0x{a:02X}" for a in sorted(other_write & usb_read)
        ],
        "suspected_iram_7e_7f_appears_in_explicit_irq_access": {
            f"0x{a:02X}": any(a in groups[k][0] | groups[k][1] for k in ENTRIES)
            for a in (0x7E, 0x7F)
        },
        "usb_xdata_immediate_dptr_write_addresses": [f"0x{a:04X}" for a in sorted(usb_xdata_write)],
        "usb_vs_other_irq_immediate_dptr_xdata_write_intersection": [
            f"0x{a:04X}" for a in sorted(usb_xdata_write & other_xdata_write)
        ],
        "usb_xdata_8080_8083_seen_in_immediate_dptr_accesses": [
            f"0x{a:04X}" for a in range(0x8080, 0x8084)
            if a in usb_xdata_read | usb_xdata_write
        ],
        "usb_dynamic_movx_caller": inspect_dynamic_movx_caller(nodes, graph),
        "usb_source_pointer_immediate_initializers": inspect_usb_source_pointer_initializers(nodes, graph),
        "usb_source_pointer_literal_summary": summarize_usb_source_pointer_initializers(
            inspect_usb_source_pointer_initializers(nodes, graph)),
        "usb_pointer_descriptor_correlations": correlate_usb_source_pointers_with_descriptors(
            inspect_usb_source_pointer_initializers(nodes, graph), memory),
        "usb_pointer_literal_classification": classify_usb_pointer_literals(
            inspect_usb_source_pointer_initializers(nodes, graph), memory),
        "usb_descriptor_pointer_bounds": inspect_usb_descriptor_pointer_bounds(
            inspect_usb_source_pointer_initializers(nodes, graph), memory),
        "hid_report_candidate_spans": inspect_hid_report_candidate_spans(
            inspect_usb_source_pointer_initializers(nodes, graph), memory),
        "xdata_address_coverage_complete": False,
        "physical_memory_ownership_verified": False,
        "irq_stack_and_register_bank_abi_verified": False,
        "indirect_iram_and_xdata_access_resolved": False,
        "safe_patch_or_hex_approved": False,
        "scope": (
            "Verified cached instruction graph and explicit direct/bit operands "
            "only. Reported addresses are conservative evidence of RAM usage; "
            "lack of a direct reference does not imply free RAM. Does not "
            "resolve modified DPTR, MOVX via @Ri, stack, vendor instructions "
            "or all IRQ contexts. The immediate-DPTR sites are possible XDATA "
            "accesses, not evidence of exclusive memory ownership. Additional "
            "unique-fallthrough DPTR tracing is a syntactic candidate analysis "
            "only; register banking, interrupts, device FIFO auto-increment, "
            "and physical address ownership remain unverified."
        ),
    }


if __name__ == "__main__":
    REPORT.parent.mkdir(exist_ok=True)
    result = inspect()
    REPORT.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    print(json.dumps({
        "verified_instructions": result["verified_instruction_boundaries"],
        "usb_iram_write_count": len(result["usb_iram_explicit_write_addresses"]),
        "shared_irq_write_count": len(
            result["usb_vs_other_irq_explicit_write_intersection"]
        ),
        "physical_ownership_verified": result["physical_memory_ownership_verified"],
    }, indent=2))
