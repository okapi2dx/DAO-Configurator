"""Experimental signed pulse deadzone using the two OEM TT counters.

Both native Timer0 expiry arms clear the reused bytes. This experiment does
not qualify their lifetime on hardware or convert pulses to degrees.
"""
import argparse
from pathlib import Path
import tempfile

import build_oem_tt_profile as base

GATE_RANGES = ((0x19F2, 0x1A15), (0x1A95, 0x1AB5))


TIMER_RANGE = (0x2C82, 0x2D02)
TIMER_HOLD_ADDRESS = 0x2CB3
TIMER_STOCK = bytes.fromhex(
    "c0 e0 c0 d0 75 d0 00 75 8c 83 75 8a 00 20 c1 1b e5 42 c3 94 1f 50 04 05 42 80 60 "
    "c2 8c c2 0a c2 2f 78 6a 76 00 78 6d 76 00 80 50 e5 42 c3 94 0a 50 12 05 42 "
    "a2 b4 92 1d a2 1d 30 19 01 b3 50 3b c2 2b 80 37 c2 8c c2 0a c2 2f 78 6d 76 00 "
    "78 6a 76 00 75 3f 00 75 30 80 75 34 00 53 2b af 78 6f 76 00 c2 2c c2 2a "
    "78 86 e6 b4 01 04 78 8b 76 00 c2 40 c2 41 78 89 76 00 08 76 00 d0 d0 d0 e0 32"
)


def atomic_timer_code(mode, hold_ticks, *, compact=False, fixed_analog_axis=False):
    """Keep expiry transitions atomic without adding an interrupt stack byte.

    Timer0 can only enter this ISR while both EA and ET0 are enabled. Mask EA
    as the first instruction and restore it before RETI, so its entry state is
    known and does not need a PUSH/POP slot.
    """
    separate_zero_hold = mode == "digital" and hold_ticks == 0
    separate_short_hold = mode == "digital" and (hold_ticks is None or 1 <= hold_ticks <= 30)
    separate_hold = separate_zero_hold or separate_short_hold
    code = bytearray()
    labels = {}
    branches = []

    def emit(hex_bytes):
        code.extend(bytes.fromhex(hex_bytes))

    def jump(opcode, target):
        emit(opcode + " 00")
        branches.append((len(code) - 1, target))

    def label(name):
        labels[name] = len(code)

    def pin_comparison():
        # MOV bit,C preserves carry. With EA masked, nothing can change
        # the saved pin sample before the OEM XOR with the previous pin.
        emit("a2 b4 92 1d 30 19 01 b3")

    if not separate_hold:
        # Share expiry cleanup between the two OEM arms. Carry identifies
        # C1-clear expiry. Long digital holds also reset the signed gate at
        # the idle count while keeping the output active until its own expiry.
        emit("c2 af c0 e0 c0 d0 75 d0 00")
        jump("30 8c", "reload")
        emit("e5 8c 24 20")  # Carry iff TH0 >= E0.
        jump("40", "exit")
        label("reload")
        emit("75 8c 83 75 8a 00")
        jump("20 c1", "set")
        emit("e5 42 c3 94 1f")
        jump("40", "increment")
        emit("d3")  # C1-clear expiry marker.
        label("common_expiry")
        emit("c2 8c")
        jump("80", "common_cleanup")
        label("increment")
        emit("05 42")
        jump("80", "exit")
        emit("00 00")  # Unreachable padding keeps the OEM hold operand address fixed.
        label("set")
        emit("e5 42 c3 94")
        if TIMER_RANGE[0] + len(code) != TIMER_HOLD_ADDRESS:
            raise ValueError("unexpected long-hold Timer0 operand address")
        code.append(10 if hold_ticks is None else hold_ticks)
        jump("50", "common_expiry")  # C1-set expiry marker is carry clear.
        if mode == "digital":
            emit("e5 42")
            jump("b4 1f", "before_release")
            emit("e4 f5 6a f5 6d")
            label("before_release")
        pin_comparison()
        jump("50", "increment")
        emit("c2 2b")
        jump("80", "increment")
        label("common_cleanup")
        emit("c2 0a c2 2f e4 f5 6a f5 6d")
        jump("50", "release")
        emit("78 6d")
        jump("80", "exit")
        label("release")
        emit("f5 3f 75 30 80 f5 34")
        emit("53 2b af 78 6f f6 c2 2c c2 2a")
        if mode == "digital":
            emit("78 8b f6 c2 40 c2 41 78 89 f6 08 f6")
        elif fixed_analog_axis:
            # Preserve the analog axis at expiry, irrespective of USB mode.
            emit("c2 40 c2 41 78 89 f6 08 f6")
        elif compact:
            # Test the stored OEM mode without replacing A=0. The same
            # accumulator then clears the OEM mode-1 axis and final bytes.
            emit("78 86")
            jump("b6 01", "finish_release")
            emit("78 8b f6")
            label("finish_release")
            emit("c2 40 c2 41 78 89 f6 08 f6")
        else:
            emit("78 86 e6 b4 01 04 78 8b 76 00")
            emit("c2 40 c2 41 78 89 76 00 08 76 00")
        label("exit")
        emit("d0 d0 d0 e0 d2 af 32")
    else:
        emit("c2 af")  # Timer0 entry guarantees EA was set.
        emit("c0 e0 c0 d0 75 d0 00")
        jump("80", "check_rearm")
        emit("00")  # Keep the fixed hold operand address.
        label("reload_low")
        emit("75 8a 00")
        jump("20 c1", "set")
        label("idle_compare")
        emit("e5 42 c3 94 1f")
        jump("50", "clear_expiry")
        label("increment")
        emit("05 42")
        jump("80", "exit")
        label("clear_expiry")
        emit("c2 8c c2 0a c2 2f")
        emit("78 6d e4 f5 6a f6")  # Preserve the OEM final bank-0 R0.
        jump("80", "exit")
        emit("00 00")  # Unreachable padding keeps the OEM hold operand address fixed.
        label("set")
        emit("e5 42 c3 94")
        if TIMER_RANGE[0] + len(code) != TIMER_HOLD_ADDRESS:
            raise ValueError("unexpected atomic Timer0 hold operand address")
        code.append(10 if hold_ticks is None else hold_ticks)
        if separate_zero_hold:
            # At count zero release the OEM digital output, but keep the angular
            # gate and Timer0 alive. Count 31 uses the OEM C1-clear idle reset.
            jump("60", "set_expiry")
            emit("c3 94 1f")
            jump("50", "clear_expiry")
            emit("05 42")
            jump("80", "exit")
        else:
            jump("60", "set_expiry")
            jump("40", "before_release")
            jump("80", "idle_compare")
        label("set_expiry")
        if separate_zero_hold and not compact:
            emit("05 42 c2 0a c2 2f e4")
        else:
            emit("05 42 c2 0a c2 2f")  # A is already zero at equality.
        emit("f5 3f 75 30 80 f5 34")
        use_accumulator = separate_short_hold or compact
        emit("53 2b af 78 6f f6 c2 2c c2 2a" if use_accumulator else "53 2b af 78 6f 76 00 c2 2c c2 2a")
        if use_accumulator:
            emit("78 8b f6")
        else:
            emit("78 8b 76 00")  # Digital mode is fixed at generation.
        emit("c2 40 c2 41 78 89 f6 08 f6" if use_accumulator else "c2 40 c2 41 78 89 76 00 08 76 00")
        label("exit")
        emit("d0 d0 d0 e0 d2 af 32")  # Restore the enabled EA state required for Timer0 entry.
        label("check_rearm")
        # INT1 can run before the first CLR EA and rearm the running timer at
        # E0C0. A normal promptly serviced overflow starts near 0000.
        # Retain the new sensor interval instead of servicing the old expiry.
        jump("30 8c", "normal_reload")  # TR0 clear: no running rearm.
        if compact:
            emit("e5 8c 24 20")  # Same unsigned comparison as the shared expiry arm.
            jump("40", "exit")
        else:
            emit("e5 8c c3 94 e0")
            jump("50", "exit")
        label("normal_reload")
        emit("75 8c 83")
        jump("80", "reload_low")
        if separate_short_hold:
            label("before_release")
            pin_comparison()
            jump("50", "increment")
            emit("c2 2b")
            jump("80", "increment")
    for offset, target in branches:
        displacement = labels[target] - offset - 1
        if not -128 <= displacement <= 127:
            raise ValueError("Timer0 branch out of range")
        code[offset] = displacement & 255
    size = TIMER_RANGE[1] - TIMER_RANGE[0]
    if len(code) > size:
        raise ValueError("atomic Timer0 exceeds OEM ISR space")
    return bytes(code).ljust(size, b"\x00")


def validate_runtime_deadzone_address(address):
    if type(address) is not int or not 0x30 <= address < 0x80 or address in (0x6A, 0x6D):
        raise ValueError("runtime probe requires a separate direct IRAM byte")


def runtime_deadzone_update_code(address):
    """Return an offline SET routine. A is the input; carry reports acceptance."""
    validate_runtime_deadzone_address(address)
    update = bytes((
        0xC0, 0xA8,        # PUSH IE
        0xC2, 0xAF,        # CLR EA
        0xF5, address,     # Publish the new threshold.
        0x75, 0x6A, 0,     # Discard pending movement and the latched direction.
        0x75, 0x6D, 0,
        0xD0, 0xA8,        # POP IE, restoring the caller's interrupt state.
    ))
    return bytes((0xB4, 51, 0, 0x50, len(update))) + update + b"\x22"


def gate_code(start, end, deadzone, positive, *, runtime_deadzone_address=None):
    """Assemble a fixed gate or a CPU probe using a caller-provided RAM byte.

    A runtime caller must reserve the byte, validate values in 0..50, and
    reset pending movement and the accepted direction when changing it.
    The HEX builder below only publishes the fixed form.
    """
    if runtime_deadzone_address is not None:
        validate_runtime_deadzone_address(runtime_deadzone_address)
        if deadzone is not None:
            raise ValueError("runtime probe cannot also specify a fixed threshold")
    code = bytearray()
    labels = {}
    branches = []

    def emit(*values):
        code.extend(values)

    def branch(target, *opcode):
        emit(*opcode, 0)
        branches.append((len(code) - 1, target))

    emit(0xD2 if positive else 0xC2, 0x30)  # OEM raw direction
    emit(0x05 if positive else 0x15, 0x6A)  # signed pending
    emit(0xE5, 0x6A)
    if positive:
        branch("reject", 0x60)  # zero
        branch("reject", 0x20, 0xE7)  # negative
    else:
        branch("reject", 0x30, 0xE7)  # nonnegative
    emit(0xE5, 0x6D, 0x14 if positive else 0x04)
    branch("accept", 0x60)  # already accepted direction
    emit(0xE5, 0x6A)
    if runtime_deadzone_address is None:
        emit(0xC3, 0x94, deadzone + 1 if positive else 256 - deadzone)
        branch("reject", 0x40 if positive else 0x50)
    else:
        if positive:
            emit(0xD3)  # Compare the positive pulse count against threshold + 1.
        else:
            emit(0xF4, 0xC3)  # Complement gives the negative magnitude minus one.
        emit(0x95, runtime_deadzone_address)
        if not positive:
            emit(0xB3)  # Keep the fixed negative gate's carry at both exits.
        branch("latch", 0x50 if positive else 0x40)
        labels["reject"] = len(code)
        emit(0x02, 0x1B, 0x1F)
        labels["latch"] = len(code)
    emit(0x75, 0x6D, 1 if positive else 255)
    labels["accept"] = len(code)
    emit(0x75, 0x6A, 0)
    if runtime_deadzone_address is None:
        branch("output", 0x80)
        labels["reject"] = len(code)
        emit(0x02, 0x1B, 0x1F)
    labels["output"] = end - start
    if len(code) > end - start:
        raise ValueError("gate exceeds native instruction space")
    for offset, target in branches:
        displacement = labels[target] - offset - 1
        if not -128 <= displacement <= 127:
            raise ValueError("gate branch out of range")
        code[offset] = displacement & 255
    return bytes(code).ljust(end - start, b"\x00")


def build(mode, reverse, gain, deadzone, destination, *, hold_ticks=None, compact_timer=False,
          fixed_analog_axis=False):
    if type(deadzone) is not int or not 1 <= deadzone <= 50:
        raise ValueError("experimental pulse deadzone must be 1..50")
    if not destination.name.lower().endswith("_angular_experimental.hex"):
        raise ValueError("use a separate *_angular_experimental.hex filename")
    stock_path = base.ROOT / "stock" / "SS001_v1.23.hex"
    stock_bytes = stock_path.read_bytes()
    stock = base.load_hex(stock_path)
    with tempfile.TemporaryDirectory() as directory:
        profile = Path(directory) / "base.hex"
        report = base.build(mode, reverse, gain, None, None, profile, hold_ticks=hold_ticks,
                            fixed_analog_axis=fixed_analog_axis)
        image = base.load_hex(profile)
    for branch, bit, (start, end), positive in zip(
        (0x19EB, 0x1A8E), (0x2D, 0x29), GATE_RANGES, (True, False)
    ):
        if bytes(image[i] for i in range(branch, branch + 3)) != bytes((0x20, bit, 0x0F)):
            raise ValueError("unexpected OEM direction branch")
        if any(image[i] != stock[i] for i in range(start, end)):
            raise ValueError("experimental gate would replace modified axis code")
        image[branch + 2] = start - (branch + 3)
        image.update(enumerate(gate_code(start, end, deadzone, positive), start))
    timer_start, timer_end = TIMER_RANGE
    if bytes(stock[i] for i in range(timer_start, timer_end)) != TIMER_STOCK:
        raise ValueError("unexpected OEM Timer0 ISR")
    if not base.stock_tt_timer_paths_preserved(stock, image, mode, hold_ticks,
                                              fixed_analog_axis=fixed_analog_axis):
        raise ValueError("unexpected fixed-profile Timer0 before atomic patch")
    timer = atomic_timer_code(mode, hold_ticks, compact=compact_timer, fixed_analog_axis=fixed_analog_axis)
    image.update(enumerate(timer, timer_start))
    changed = sorted(i for i in stock if stock[i] != image[i])
    allowed = base.profile_patch_addresses(mode, hold_ticks, fixed_analog_axis=fixed_analog_axis) | {0x19ED, 0x1A90}
    for start, end in (*GATE_RANGES, TIMER_RANGE):
        allowed.update(range(start, end))
    # Preserve every OEM byte outside the TT patch, including all USB and
    # I2C code. The fixed profile needs no EEPROM configuration record.
    if (image.keys() != stock.keys() or max(image) >= base.UPDATER_IMAGE_BYTES
            or any(i >= base.APP_END for i in changed) or set(changed) - allowed):
        raise ValueError("experimental profile exceeds native address coverage")
    if not base.stock_usb_paths_preserved(stock, image) or not base.stock_i2c_update_entry_preserved(stock, image):
        raise ValueError("experimental profile modified OEM USB/I2C")
    if bytes(image[i] for i in range(timer_start, timer_end)) != timer:
        raise ValueError("experimental Timer0 differs from expected atomic code")
    output = base.updater_records(stock_bytes, image)
    if len(output) != len(stock_bytes):
        raise ValueError("experimental profile changed updater record length")
    with tempfile.TemporaryDirectory() as directory:
        staged = Path(directory) / "verify.hex"
        staged.write_bytes(output)
        if base.load_hex(staged) != image:
            raise ValueError("experimental profile failed HEX roundtrip")
    report.update(
        sha256=base.digest(output),
        changed_stock_ranges=base.ranges(changed),
        stock_tt_isr_paths_byte_identical=False,
        angular_gate_experimental=True,
        angular_gate_state_bytes=["0x6A", "0x6D"],
        angular_gate_indirect_ram_ownership_qualified=False,
        angular_gate_additional_state_bytes=0,
        app_recorded_bytes=sum(address < base.APP_END for address in image),
        app_limit_bytes=base.APP_END,
        angular_gate_timer0_atomic_reset_implemented=True,
        angular_gate_timer0_additional_stack_bytes=0,
        angular_gate_timer0_atomic_reset_qualified=False,
        angular_gate_zero_hold_stale_expiry_guard=(mode == "digital" and hold_ticks == 0),
        angular_gate_independent_hold_stale_expiry_guard=(mode == "digital"),
        angular_gate_timer0_hold_operand=f"0x{TIMER_HOLD_ADDRESS:04X}",
        angular_gate_timeout=("OEM count 31 idle reset and independent fixed-hold release"
                              if mode == "digital"
                              else "OEM Timer0 expiry, unqualified milliseconds"),
        flash_ready=False,
    )
    report["profile"]["deadzone"] = "experimental signed pulses"
    report["profile"]["deadzone_pulses"] = deadzone
    if mode == "analog":
        report["angular_gate_timer0_stale_expiry_guard"] = True
    if compact_timer:
        report["angular_gate_timer0_revision"] = "compact"
    destination.parent.mkdir(parents=True, exist_ok=True)
    base.publish_profile(destination, output, report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=("analog", "digital"), required=True)
    parser.add_argument("--reverse", action="store_true")
    parser.add_argument("--gain", type=int, default=1)
    parser.add_argument("--deadzone-pulses", type=int, required=True)
    parser.add_argument("--hold-ticks", type=int)
    parser.add_argument("--compact-timer", action="store_true")
    parser.add_argument("--fixed-analog-axis", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    build(args.mode, args.reverse, args.gain, args.deadzone_pulses, args.output,
          hold_ticks=args.hold_ticks, compact_timer=args.compact_timer, fixed_analog_axis=args.fixed_analog_axis)
