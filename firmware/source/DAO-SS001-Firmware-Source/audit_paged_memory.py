"""Compare memory-space layouts using disposable SDCC sources.

Paged external RAM uses the 8051 P2 page register. This experiment does not
establish its physical backing, ownership, startup value, or interrupt ABI.
"""
import argparse
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import audit_full_tt_rom as full
from build_offline_overlay import OVERLAY_START
from oem_tt_descriptor import patch_descriptor
from rom_gate import APP_END, STOCK, parse_hex
from rom_component_budget import parse_rel_areas

ROOT = Path(__file__).resolve().parent

# Only these modules have all short-call targets on the caller's 2 KiB
# page in the I/O layout. SDCC's linker checks each relocation again.
IO_SHORT_CALL_MODULES = {
    "tt_codec", "tt_journal", "mp01006_at24c128_reader",
    "mp01006_serial_candidate", "mp01006_serial_restart",
}


def replace_once(path, old, new):
    source = path.read_text(encoding="utf-8")
    if source.count(old) != 1:
        raise ValueError(f"expected one source pattern in {path.name}")
    path.write_text(source.replace(old, new), encoding="utf-8")


def prepare_sources(folder):
    firmware = folder / "firmware"
    motion = folder / "motion"
    shutil.copytree(full.FIRMWARE, firmware)
    shutil.copytree(full.MOTION, motion)
    for name in ("tt_runtime.h", "tt_small_motion.c"):
        replace_once(firmware / name, "__data tt_runtime", "__pdata tt_runtime")
    replace_once(firmware / "tt_runtime.c", "tt_runtime __data *state",
                 "tt_runtime __pdata *state")
    replace_once(firmware / "tt_codec.h", "#define TT_BUFFER __idata",
                 "#define TT_BUFFER __pdata")
    replace_once(firmware / "tt_persist.c", "static __data uint8_t first",
                 "static __pdata uint8_t first")
    replace_once(motion / "state_memory.h", "#define SS001_STATE __idata",
                 "#define SS001_STATE __pdata")
    return firmware, motion


def link_paged_overlay(*, with_io=False, omit_motion=False, fixed_config=False,
                       sensitivity=10, deadzone=0, hold_ms=0, mode=0,
                       fixed_rom_minimal=True, fixed_output_only=False):
    if fixed_output_only and (not fixed_config or not mode & 1 or omit_motion):
        raise ValueError("fixed output-only requires fixed digital motion")
    if omit_motion and not with_io:
        raise ValueError("motion omission is only supported for the I/O size experiment")
    if fixed_config and not (1 <= sensitivity <= 10 and 0 <= deadzone <= 50
                             and 0 <= hold_ms <= 255 and 0 <= mode <= 3):
        raise ValueError("invalid build-time TT settings")
    with tempfile.TemporaryDirectory(prefix="ss001-paged-layout-") as temporary:
        folder = Path(temporary)
        firmware, motion = prepare_sources(folder)
        if omit_motion:
            # Deliberately omit the motion routine to measure an upper bound
            # for stock reuse. This does not implement any sensor hook.
            (firmware / "tt_small_motion.c").write_text(
                '#include "tt_runtime.h"\n__pdata tt_runtime tt_small_state;\n',
                encoding="ascii",
            )
        objects = folder / "objects"
        objects.mkdir()
        sources = [firmware / "tt_small_motion.c",
                   *(firmware / (name + ".c") for name in full.INTEGRATED_COMPONENTS),
                   firmware / "tt_ep0.c", firmware / "tt_runtime.c"]
        if fixed_config:
            sources = [source for source in sources if source.stem not in
                       ("tt_codec", "tt_journal", "tt_persist", "tt_hid_payload", "tt_ep0")]
        io_flags = []
        if with_io:
            # Keep the I2C short calls and their targets together after
            # motion crosses the first page boundary.
            if fixed_config:
                # Fixed builds retain the stock USB/I2C paths. Only link the
                # OEM-pass-through service to check it needs no persistence.
                sources.append(firmware / "tt_usb_service.c")
            else:
                sources[1:1] = [motion / "mp01006_at24c128_reader.c",
                                motion / "mp01006_serial_candidate.c",
                                motion / "mp01006_serial_restart.c"]
                sources.extend([firmware / "tt_usb_service.c", firmware / "tt_slots_at24c128.c",
                                motion / "mp01006_usb_candidate.c"])
            # Addresses belong to the virtual EEPROM fixture only.
                io_flags = ["-DSS001_EXPERIMENTAL_MP01006", "-DSS001_AT24_WRITE_CANDIDATE",
                            "-DSS001_SERIALIZED_ROUTER", "-DSS001_TT_IO_OVERLAY",
                            "-DTT_EEPROM_SLOT0=0x0100", "-DTT_EEPROM_SLOT1=0x0140",
                            "-DTT_EEPROM_DEVICE=0", "-DTT_EEPROM_POLL_ATTEMPTS=16"]
        elif not fixed_config:
            sources.append(ROOT / "offline_overlay_slots.c")
        compiler = full.locate_sdcc()
        flags = tuple(flag for flag in full.FLAGS
                      if not with_io or flag != "-DSS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE")
        if fixed_config:
            flags += ("-DSS001_TT_BUILD_FIXED", f"-DSS001_TT_FIXED_SENSITIVITY={sensitivity}",
                      f"-DSS001_TT_FIXED_DEADZONE={deadzone}",
                      f"-DSS001_TT_FIXED_HOLD_MS={hold_ms}", f"-DSS001_TT_FIXED_MODE={mode}")
            if fixed_output_only:
                flags += ("-DSS001_TT_FIXED_OUTPUT_ONLY",)
            if fixed_rom_minimal:
                flags += ("-DSS001_TT_FIXED_ROM_MINIMAL",)
        for index, source in enumerate(sources):
            command = [compiler, "--opt-code-size", *flags,
                       "-DSS001_TT_PAGED_BUFFER", "-DSS001_TT_PAGED_CRC", *io_flags]
            if (with_io and not omit_motion and source.stem in IO_SHORT_CALL_MODULES) or (not with_io and index and not fixed_config):
                command.append("--acall-ajmp")
            subprocess.run([*command, "-I" + str(firmware), "-I" + str(motion),
                            "-c", str(source)], cwd=objects, capture_output=True, check=True)
        subprocess.run([compiler, "--code-loc", hex(OVERLAY_START), "-o", "overlay.ihx",
                        *(source.stem + ".rel" for source in sources)],
                       cwd=objects, capture_output=True, check=True)
        image = parse_hex(objects / "overlay.ihx")
        report = (objects / "overlay.mem").read_text(encoding="utf-8")
        paged = re.search(r"PAGED EXT\. RAM\s+0x([0-9A-Fa-f]+)\s+0x([0-9A-Fa-f]+)\s+(\d+)", report)
        if not paged:
            raise ValueError("paged memory section missing")
        rom_bytes = max(image) - min(image) + 1
        report = {
            "candidate_rom_bytes": rom_bytes,
            "module_cseg_bytes": {
                source.stem: parse_rel_areas((objects / (source.stem + ".rel")).read_text(
                    encoding="ascii"))["CSEG"] for source in sources
            },
            "candidate_first_address": f"0x{min(image):04X}",
            "candidate_last_address": f"0x{max(image):04X}",
            "bytes_over_oem_window": max(image) - APP_END + 1,
            "paged_xram_bytes": int(paged[3]),
            "paged_offsets": [int(paged[1], 16), int(paged[2], 16)],
            "illustrative_page_if_p2_ff": [
                f"0x{0xff00 + int(paged[1], 16):04X}",
                f"0x{0xff00 + int(paged[2], 16):04X}",
            ],
            "illustrative_page_is_qualified_ram": False,
            "usb_event_service_and_i2c_driver_linked": with_io and not fixed_config,
            "fixed_oem_ep0_passthrough_linked": with_io and fixed_config,
            "oem_usb_and_i2c_adapter_linked": False,
            "paged_memory_and_p2_qualified": False,
            "hardware_validated": False,
            "motion_routine_omitted": omit_motion,
            "build_time_fixed_settings": fixed_config,
            "fixed_output_only": fixed_output_only,
            "fixed_rom_minimal": fixed_config and fixed_rom_minimal,
            "fixed_settings": ({"sensitivity": sensitivity, "deadzone": deadzone,
                                "hold_ms": hold_ms, "mode": mode} if fixed_config else None),
        }
        return image, report


def measure():
    _, report = link_paged_overlay()
    return report


def measure_fixed(*, sensitivity=10, deadzone=0, hold_ms=0, mode=0):
    """Measure fixed settings with motion but without new USB/I2C interfaces."""
    _, report = link_paged_overlay(fixed_config=True,
                                   sensitivity=sensitivity, deadzone=deadzone,
                                   hold_ms=hold_ms, mode=mode)
    return {**report, "firmware_ready_to_flash": False}


def measure_fixed_size_samples(*, with_oem_passthrough=False):
    """Compare representative fixed builds without asserting a global bound."""
    samples = (
        (10, 0, 0, 0), (1, 0, 0, 0),
        (10, 0, 0, 1), (10, 0, 0, 2), (10, 0, 0, 3),
        (10, 0, 255, 0), (10, 0, 255, 2),
        (10, 50, 255, 3), (1, 50, 255, 3),
        (5, 12, 30, 3), (1, 50, 1, 3),
        (5, 50, 254, 3), (9, 49, 255, 3),
    )
    results = []
    for sensitivity, deadzone, hold_ms, mode in samples:
        if with_oem_passthrough:
            _, report = link_paged_overlay(
                with_io=True, fixed_config=True, sensitivity=sensitivity,
                deadzone=deadzone, hold_ms=hold_ms, mode=mode)
        else:
            report = measure_fixed(sensitivity=sensitivity, deadzone=deadzone,
                                   hold_ms=hold_ms, mode=mode)
        results.append({"settings": report["fixed_settings"],
                        "rom_bytes": report["candidate_rom_bytes"],
                        "last_address": report["candidate_last_address"],
                        "fits_oem_app_window": report["bytes_over_oem_window"] <= 0})
    return {
        "samples": results,
        "largest_sample_rom_bytes": max(item["rom_bytes"] for item in results),
        "smallest_sample_rom_bytes": min(item["rom_bytes"] for item in results),
        "oem_window_bytes": APP_END - OVERLAY_START,
        "minimum_partial_link_headroom_bytes": min(
            APP_END - int(item["last_address"], 16) - 1 for item in results
        ),
        "all_samples_fit_partial_link": all(item["fits_oem_app_window"] for item in results),
        "exhaustive_settings_coverage": False,
        "fixed_oem_ep0_passthrough_linked": with_oem_passthrough,
        "oem_usb_and_i2c_adapter_linked": False,
        "oem_tt_hook_implemented": False,
        "firmware_ready_to_flash": False,
    }


def measure_fixed_gain_mode_matrix(*, deadzone=0, hold_ms=0):
    """Exhaustively measure sensitivity/mode pairs at selected deadzone/hold.

    Other settings and OEM integration remain unqualified.
    """
    if not 0 <= deadzone <= 50 or not 0 <= hold_ms <= 255:
        raise ValueError("invalid fixed deadzone or hold time")
    results = []
    for sensitivity in range(1, 11):
        for mode in range(4):
            _, report = link_paged_overlay(
                with_io=True, fixed_config=True, sensitivity=sensitivity,
                deadzone=deadzone, hold_ms=hold_ms, mode=mode)
            results.append({
                "sensitivity": sensitivity,
                "mode": mode,
                "rom_bytes": report["candidate_rom_bytes"],
                "fits_partial_link": report["bytes_over_oem_window"] <= 0,
            })
    return {
        "fixed_deadzone": deadzone,
        "fixed_hold_ms": hold_ms,
        "sensitivity_mode_pairs_checked": len(results),
        "results": results,
        "maximum_partial_link_rom_bytes": max(row["rom_bytes"] for row in results),
        "minimum_partial_link_rom_bytes": min(row["rom_bytes"] for row in results),
        "minimum_partial_link_headroom_bytes": APP_END - OVERLAY_START - max(
            row["rom_bytes"] for row in results),
        "all_partial_links_fit": all(row["fits_partial_link"] for row in results),
        "exhaustive_settings_coverage": False,
        "oem_tt_hook_implemented": False,
        "firmware_ready_to_flash": False,
    }


def measure_with_io():
    image, report = link_paged_overlay(with_io=True)
    stock = parse_hex(STOCK)
    patch = patch_descriptor(stock, OVERLAY_START)
    descriptor_bytes = len(patch.keys() - stock.keys())
    descriptor_start = max(image) + 1
    return {
        **report,
        "feature_descriptor_rom_bytes": descriptor_bytes,
        "combined_bytes_over_oem_window": report["bytes_over_oem_window"] + descriptor_bytes,
        "descriptor_start_after_overlay": f"0x{descriptor_start:04X}",
        "descriptor_fits_after_overlay": descriptor_start + descriptor_bytes <= APP_END,
        "descriptor_and_overlay_placement_qualified": False,
    }


def measure_stock_motion_reuse_bound():
    """Estimate the best-case saving before adding OEM event hooks."""
    full_image, full_report = link_paged_overlay(with_io=True)
    partial_image, partial_report = link_paged_overlay(with_io=True, omit_motion=True)
    descriptor_size = len(patch_descriptor(parse_hex(STOCK), OVERLAY_START).keys()
                          - parse_hex(STOCK).keys())
    remaining_excess = partial_report["bytes_over_oem_window"] + descriptor_size
    descriptor_start = max(partial_image) + 1
    # These are linked module sizes, not independently removable bytes. OEM
    # adapter stubs, call relocations and physical ownership still need proof.
    reuse_candidates = {
        name: full_report["module_cseg_bytes"][name]
        for name in ("mp01006_at24c128_reader", "tt_usb_service",
                     "tt_slots_at24c128", "mp01006_usb_candidate")
    }
    return {
        "baseline_rom_bytes": full_report["candidate_rom_bytes"],
        "without_added_motion_rom_bytes": partial_report["candidate_rom_bytes"],
        "motion_omission_saving_bytes": len(full_image) - len(partial_image),
        "feature_descriptor_bytes": descriptor_size,
        "descriptor_start_after_motion_reuse_candidate": f"0x{descriptor_start:04X}",
        "descriptor_fits_after_motion_reuse_candidate": descriptor_start + descriptor_size <= APP_END,
        "remaining_excess_before_hooks_bytes": remaining_excess,
        "minimum_additional_savings_before_hooks_bytes": max(0, remaining_excess),
        "oem_reuse_candidate_module_cseg_bytes": reuse_candidates,
        "candidate_cseg_bytes_are_independently_removable": False,
        "additional_oem_hook_rom_bytes_known": False,
        "oem_motion_hook_implemented": False,
        "configurable_motion_supported": False,
        "firmware_ready_to_flash": False,
    }


def measure_oem_reuse_budget():
    """Quantify the minimum savings required for the dynamic I/O candidate."""
    bound = measure_stock_motion_reuse_bound()
    full = measure_with_io()
    candidates = bound["oem_reuse_candidate_module_cseg_bytes"]
    # Upper bound only. OEM reuse may retain part of these modules, and the
    # required stock ABI glue consumes additional bytes that are not measured.
    io_driver_cseg = (candidates["mp01006_at24c128_reader"]
                      + candidates["tt_usb_service"])
    overflow = bound["remaining_excess_before_hooks_bytes"]
    # A single driver cannot close the gap even under the unrealistic
    # assumption that its entire linked CSEG can be removed for free.
    max_single_driver_savings = max(candidates["mp01006_at24c128_reader"],
                                    candidates["tt_usb_service"])
    return {
        "full_io_with_descriptor_overflow_bytes": full["combined_bytes_over_oem_window"],
        "motion_removal_saving_bytes": bound["motion_omission_saving_bytes"],
        "remaining_overflow_after_motion_removal_bytes": bound["remaining_excess_before_hooks_bytes"],
        "candidate_module_cseg_bytes": candidates,
        "candidate_module_cseg_total_bytes": sum(candidates.values()),
        "usb_i2c_driver_cseg_upper_bound_bytes": io_driver_cseg,
        "minimum_usb_i2c_driver_savings_before_hooks_bytes": overflow,
        "minimum_driver_savings_fraction_before_hooks": round(overflow / io_driver_cseg, 4),
        "largest_single_driver_cseg_upper_bound_bytes": max_single_driver_savings,
        "minimum_overflow_if_only_one_driver_removed_bytes": max(0, overflow - max_single_driver_savings),
        "hypothetical_headroom_if_both_drivers_entirely_removed_bytes": (
            io_driver_cseg - overflow),
        "usb_i2c_driver_removal_implemented": False,
        "additional_hook_rom_bytes_known": False,
        "candidate_module_savings_verified": False,
        "actual_oem_entrypoint_abi_verified": False,
        "firmware_ready_to_flash": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--with-io", action="store_true", help="link USB and I2C drivers")
    parser.add_argument("--stock-motion-bound", action="store_true",
                        help="measure a partial link with the motion routine omitted")
    parser.add_argument("--fixed", action="store_true", help="measure compile-time fixed TT settings")
    parser.add_argument("--fixed-samples", action="store_true", help="compare representative fixed settings ROM sizes")
    parser.add_argument("--fixed-gain-mode-matrix", action="store_true", help="measure 40 fixed sensitivity/mode pairs")
    parser.add_argument("--reuse-budget", action="store_true", help="report remaining ROM savings needed for OEM reuse")
    parser.add_argument("--sensitivity", type=int, default=10)
    parser.add_argument("--deadzone", type=int, default=0)
    parser.add_argument("--hold-ms", type=int, default=0)
    parser.add_argument("--mode", type=int, default=0)
    args = parser.parse_args()
    if sum((args.with_io, args.stock_motion_bound, args.fixed, args.fixed_samples,
            args.fixed_gain_mode_matrix,
            args.reuse_budget)) > 1:
        parser.error("select only one measurement")
    if not args.fixed and not args.fixed_gain_mode_matrix and (args.sensitivity, args.deadzone, args.hold_ms, args.mode) != (10, 0, 0, 0):
        parser.error("fixed setting arguments require --fixed")
    if args.fixed_gain_mode_matrix and (args.sensitivity, args.mode) != (10, 0):
        parser.error("matrix checks all sensitivity and mode values")
    try:
        result = (measure_oem_reuse_budget() if args.reuse_budget else
                  measure_fixed_size_samples() if args.fixed_samples else
                  measure_fixed_gain_mode_matrix(deadzone=args.deadzone,
                                                 hold_ms=args.hold_ms) if args.fixed_gain_mode_matrix else
                  measure_fixed(sensitivity=args.sensitivity, deadzone=args.deadzone,
                                hold_ms=args.hold_ms, mode=args.mode) if args.fixed
                  else measure_stock_motion_reuse_bound() if args.stock_motion_bound
                  else measure_with_io() if args.with_io else measure())
    except ValueError as exc:
        parser.error(str(exc))
    name = ("oem-reuse-budget.json" if args.reuse_budget else
            "fixed-size-samples.json" if args.fixed_samples else
            "fixed-gain-mode-matrix.json" if args.fixed_gain_mode_matrix else
            "stock-motion-reuse-bound.json" if args.stock_motion_bound else
            "fixed-settings-feasibility.json" if args.fixed else
            "paged-io-feasibility.json" if args.with_io else "paged-memory-feasibility.json")
    path = ROOT / "build" / name
    path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))
