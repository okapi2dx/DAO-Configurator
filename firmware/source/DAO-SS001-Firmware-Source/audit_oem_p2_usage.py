"""Audit P2 use in verified stock instructions; no hardware I/O."""
import json
from pathlib import Path

from audit_oem_iram_ownership import ENTRIES, LISTING, STOCK, audit, build_graph, operands, parse_hex, reach

ROOT = Path(__file__).resolve().parent


def inspect():
    if not audit(STOCK)["stock_identical"]:
        raise ValueError("OEM baseline changed")
    image = parse_hex(STOCK)
    nodes, graph, _ = build_graph(image, LISTING.read_text(encoding="utf-8"))
    reachable = {name: reach(graph, entry) for name, entry in ENTRIES.items()}
    sites = []
    for pc, node in sorted(nodes.items()):
        for address, access, mode in operands(bytes.fromhex(node["bytes"])):
            if address == 0xA0:
                sites.append({
                    "address": f"0x{pc:04X}", "bytes": node["bytes"],
                    "access": access, "mode": mode,
                    "reachable_from": [name for name, pcs in reachable.items() if pc in pcs],
                })
    init = [site for site in sites if site["address"] == "0x3457"]
    if len(init) != 1 or init[0]["bytes"].lower() != "75 a0 ff":
        raise ValueError("OEM P2 initialization differs")
    writes = [site for site in sites if site["access"] == "write"]
    bits = [site for site in sites if site["mode"] == "bit" and site["access"] == "read"]
    if not bits:
        raise ValueError("OEM P2 bit-read evidence missing")
    # The second opcode byte is the 8051 bit address for JB/JNB and
    # other bit-addressed instructions. Group by actual P2 pin rather
    # than treating all reads as an undifferentiated port access.
    bit_reads_by_pin = {
        f"P2.{pin}": [site["address"] for site in bits
                       if int(site["bytes"].split()[1], 16) == 0xA0 + pin]
        for pin in range(8)
    }
    if sum(map(len, bit_reads_by_pin.values())) != len(bits):
        raise ValueError("unclassified OEM P2 bit read")
    return {
        "stock_sha256": audit(STOCK)["stock_sha256"],
        "initialization": init[0],
        "verified_p2_access_sites": sites,
        "verified_p2_bit_reads": len(bits),
        "verified_p2_bit_reads_by_pin": bit_reads_by_pin,
        "verified_p2_writes": len(writes),
        "irq_graph_direct_p2_write_sites": {
            name: [site["address"] for site in writes if name in site["reachable_from"]]
            for name in ENTRIES
        },
        "irq_indirect_dispatch_and_nested_calls_resolved": False,
        "physical_p2_pin_semantics_verified": False,
        "paged_xdata_page_ownership_verified": False,
        "hardware_qualified": False,
        "limitations": [
            "Verified instruction boundaries and bounded graph only.",
            "P2 bit reads also use port pins; external electrical values are not modeled.",
            "Indirect jumps, nested interrupts and vendor-specific memory decode remain unresolved.",
        ],
    }


if __name__ == "__main__":
    result = inspect()
    (ROOT / "build" / "oem-p2-usage-audit.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({key: result[key] for key in (
        "initialization", "verified_p2_bit_reads", "verified_p2_writes",
        "irq_graph_direct_p2_write_sites", "paged_xdata_page_ownership_verified"
    )}, indent=2))
