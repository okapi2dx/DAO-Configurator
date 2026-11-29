"""Inventory standard USB descriptors embedded in the verified OEM HEX.

The presence of descriptor bytes does not prove which identity is active,
which HID report formats are advertised, or how EP0 dispatch works.
"""

import json
from pathlib import Path

from rom_gate import STOCK, audit, parse_hex


ROOT = Path(__file__).resolve().parent


def extract(memory: dict[int, int], address: int, size: int) -> bytes | None:
    values = [memory.get(address + offset) for offset in range(size)]
    if any(value is None for value in values):
        return None
    return bytes(values)


def inventory(memory: dict[int, int]) -> dict:
    devices = []
    hids = []
    for address in sorted(memory):
        pair = extract(memory, address, 2)
        if pair == b"\x12\x01":
            record = extract(memory, address, 18)
            if record and record[7] in (8, 16, 32, 64) and record[17] > 0:
                devices.append({
                    "address": f"0x{address:04X}",
                    "vid": f"0x{int.from_bytes(record[8:10], 'little'):04X}",
                    "pid": f"0x{int.from_bytes(record[10:12], 'little'):04X}",
                    "descriptor_bytes": record.hex(" "),
                })
        elif pair == b"\x09\x21":
            record = extract(memory, address, 9)
            if record and record[5] == 1 and record[6] == 0x22:
                hids.append({
                    "address": f"0x{address:04X}",
                    "report_descriptor_length": int.from_bytes(record[7:9], "little"),
                    "descriptor_bytes": record.hex(" "),
                })
    return {
        "device_descriptors": devices,
        "hid_descriptors": hids,
        "active_vid_pid_qualified": False,
        "feature_report_id_and_length_qualified": False,
        "ep0_set_get_routing_qualified": False,
    }


if __name__ == "__main__":
    baseline = audit(STOCK)
    result = {"stock_sha256": baseline["stock_sha256"], **inventory(parse_hex(STOCK))}
    destination = ROOT / "build" / "stock-usb-descriptor-inventory.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
