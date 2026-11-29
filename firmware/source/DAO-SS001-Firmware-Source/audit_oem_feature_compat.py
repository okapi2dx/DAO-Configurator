"""Read-only HID report layout audit of the OEM 1CCF:8048 joystick.

The HEX contains multiple USB identities. Normal-mode interface 1 maps to
a 50-byte descriptor candidate at 0x056F, corroborated by historical USB
enumeration. Parsing bytes does not establish an EP0 Feature hook.
"""
import json
from pathlib import Path

from rom_gate import STOCK, audit, parse_hex

ROOT = Path(__file__).resolve().parent
HID_INPUT = 8
HID_OUTPUT = 9
HID_FEATURE = 11


def parse_report_items(raw: bytes) -> dict:
    """Count report bits by main item type and Report ID, validating framing."""
    result: dict[str, dict[str, int]] = {"input": {}, "output": {}, "feature": {}}
    global_state = (0, 0, 0)  # report size (bits), count, report ID (0 means absent)
    stack: list[tuple[int, int, int]] = []
    collections = 0
    offset = 0
    main_kinds = {HID_INPUT: "input", HID_OUTPUT: "output", HID_FEATURE: "feature"}
    while offset < len(raw):
        prefix = raw[offset]
        offset += 1
        if prefix == 0xFE:
            if offset + 2 > len(raw):
                raise ValueError("truncated long item header")
            length = raw[offset]
            if offset + 2 + length > len(raw):
                raise ValueError("truncated long item")
            offset += 2 + length
            continue
        size_code = prefix & 3
        size = 4 if size_code == 3 else size_code
        if offset + size > len(raw):
            raise ValueError("truncated short item")
        value = int.from_bytes(raw[offset:offset + size], "little")
        offset += size
        kind = (prefix >> 2) & 3
        tag = (prefix >> 4) & 15
        if kind == 1:  # global item
            report_size, count, report_id = global_state
            if tag == 7:
                report_size = value
            elif tag == 8:
                if value == 0:
                    raise ValueError("Report ID 0 cannot be declared")
                report_id = value
            elif tag == 9:
                count = value
            elif tag == 10:
                stack.append(global_state)
            elif tag == 11:
                if not stack:
                    raise ValueError("global POP without PUSH")
                global_state = stack.pop()
                continue
            global_state = (report_size, count, report_id)
        elif kind == 0:
            if tag == 10:
                collections += 1
            elif tag == 12:
                collections -= 1
                if collections < 0:
                    raise ValueError("collection underflow")
            elif tag in main_kinds:
                report_size, count, report_id = global_state
                if report_size == 0 or count == 0:
                    raise ValueError("missing report size/count")
                key = main_kinds[tag]
                id_key = str(report_id)
                result[key][id_key] = result[key].get(id_key, 0) + report_size * count
    if collections or stack:
        raise ValueError("unbalanced HID collections or global PUSH")
    return result


def read_contiguous(memory: dict[int, int], address: int, count: int) -> bytes:
    if not all(address + i in memory for i in range(count)):
        raise ValueError(f"missing OEM byte in descriptor at 0x{address:04X}")
    return bytes(memory[address + i] for i in range(count))


def preview_unnumbered_feature(gamepad_report: bytes) -> dict:
    """Estimate a descriptor-only option without changing OEM Input framing.

    This constructs bytes in memory for inspection only. Even a valid HID
    layout does not establish firmware EP0 handling or safe ROM placement.
    """
    if not gamepad_report.endswith(b"\xc0\xc0"):
        raise ValueError("unexpected OEM gamepad collection suffix")
    original = parse_report_items(gamepad_report)
    if original["input"] != {"0": 40} or original["feature"]:
        raise ValueError("unexpected OEM gamepad report layout")

    # Vendor Usage Page/Usage, unsigned 0..255, eight 8-bit Feature fields.
    # No Report ID item is used, preserving the OEM five-byte Input report.
    extension = bytes.fromhex(
        "06 00 ff 09 01 15 00 26 ff 00 75 08 95 08 b1 02"
    )
    candidate = gamepad_report[:-2] + extension + gamepad_report[-2:]
    layout = parse_report_items(candidate)
    if layout["input"] != original["input"] or layout["feature"] != {"0": 64}:
        raise ValueError("candidate changed OEM Input or Feature framing")
    return {
        "candidate_descriptor_hex": candidate.hex(),
        "candidate_descriptor_bytes": len(candidate),
        "added_descriptor_bytes": len(extension),
        "oem_input_report_remains_five_unnumbered_bytes": True,
        "proposed_feature_report_id": 0,
        "proposed_feature_payload_bytes": 8,
        "stock_ep0_feature_set_accepts_proposed_id": False,
        "requires_new_ep0_feature_set_dispatch": True,
        "usb_hook_or_rom_placement_qualified": False,
        "note": "OEM synthetic SET Feature rejects ID 0. Descriptor-only option requires a new EP0 SET dispatch, GET/readback, length/ready verification, safe relocation, RAM/loader analysis, and Configurator ID 0 support before device use.",
    }


def inventory(memory: dict[int, int], sample_path: Path | None = None) -> dict:
    device = read_contiguous(memory, 0x0427, 18)
    config = read_contiguous(memory, 0x0439, 91)
    if device[:2] != b"\x12\x01" or device[8:12] != bytes.fromhex("cf 1c 48 80"):
        raise ValueError("unexpected OEM normal-mode VID/PID")
    if config[:4] != bytes.fromhex("09 02 5b 00") or config[4] != 3:
        raise ValueError("unexpected OEM normal-mode configuration")
    interface_descriptors = [
        (0, 0x044B, 0x0540, 47),
        (1, 0x0464, 0x056F, 50),
        (2, 0x0484, 0x0501, 63),
    ]
    report_rows = []
    for interface, hid_address, report_address, length in interface_descriptors:
        hid = read_contiguous(memory, hid_address, 9)
        if hid[:2] != b"\x09\x21" or hid[7:9] != length.to_bytes(2, "little"):
            raise ValueError(f"OEM interface {interface} HID length changed")
        layout = parse_report_items(read_contiguous(memory, report_address, length))
        report_rows.append({
            "interface": interface,
            "hid_header_address": f"0x{hid_address:04X}",
            "report_descriptor_candidate_address": f"0x{report_address:04X}",
            "descriptor_length": length,
            "layout_bits_by_report_id": layout,
        })
    sample_match = None
    if sample_path is not None and sample_path.exists():
        sample = json.loads(sample_path.read_text(encoding="utf-8"))
        sample_match = (
            sample.get("identity") == "VID_1CCF&PID_8048"
            and sample.get("configuration_hex", "").lower().replace(" ", "") == config.hex()
        )
    gamepad = report_rows[1]["layout_bits_by_report_id"]
    gamepad_bytes = read_contiguous(memory, 0x056F, 50)
    return {
        "normal_mode_vid_pid": "1CCF:8048",
        "historic_normal_mode_standard_configuration_matches_stock": sample_match,
        "reports": report_rows,
        "stock_gamepad_input_bits": gamepad["input"].get("0", 0),
        "stock_gamepad_report_id_one_eight_byte_feature": gamepad["feature"].get("1") == 64,
        "stock_gamepad_feature_present": bool(gamepad["feature"]),
        "stock_gamepad_input_payload_preserved": gamepad["input"].get("0") == 40,
        "stock_usb_feature_set_get_qualified": False,
        "unnumbered_feature_descriptor_preview": preview_unnumbered_feature(gamepad_bytes),
        "note": "Stock normal-mode gamepad is an unnumbered 40-bit Input report with no advertised Feature. A new Report ID 1 / eight-byte Feature requires its own HID descriptor and verified EP0 route. The historic standard configuration does not establish current device state.",
    }


if __name__ == "__main__":
    root = ROOT.parent
    result = inventory(parse_hex(STOCK), root / "work" / "dao-normal-usb-descriptors.json")
    result["stock_sha256"] = audit(STOCK)["stock_sha256"]
    destination = ROOT / "build" / "stock-normal-hid-feature-audit.json"
    destination.parent.mkdir(exist_ok=True)
    destination.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


