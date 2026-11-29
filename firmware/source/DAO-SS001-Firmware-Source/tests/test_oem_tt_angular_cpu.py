"""Verify signed-pulse experimental HEX on persistent 8051 IRQ state."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from rom_gate import STOCK, parse_hex
from test_oem_tt_direction_cpu import FIXTURE as DIRECTION_FIXTURE
import test_updater_parser_cpu

FIXTURE = DIRECTION_FIXTURE.split("static int run(")[0].replace(
    "0x1a13 || cpu->mPC == 0x1ab3", "0x1a15 || cpu->mPC == 0x1ab5"
).replace("REG_SP] == 0x50", "REG_SP] == 0xac").replace(
    "static int irq(", "static unsigned ram_guard, ram_fault;\n\nstatic int irq("
).replace(
    "cpu->mPC = entry;",
    "cpu->mPC = entry;\n    unsigned saved_guard = ram_guard;\n"
    "    if (entry == 0x19a8 || entry == 0x2c82) ram_guard = 0;"
).replace(
    "return cpu->mPC == return_pc",
    "ram_guard = saved_guard;\n    return !ram_fault && cpu->mPC == return_pc"
) + r"""
/* Observe reads and writes even when the stored value does not change. */
void observe_tt_ram(struct em8051 *cpu, uint8_t address, unsigned write) {
    if (ram_guard && (address == 0x6a || address == 0x6d)) {
        if (!ram_fault)
            fprintf(stderr, "unexpected TT RAM %s pc=%04x address=%02x\n",
                    write ? "write" : "read", cpu->mPC, address);
        ++ram_fault;
    }
}

static uint8_t fifo[49];
static unsigned fifo_count, fifo_fault;

static void fifo_write(struct em8051 *cpu, uint16_t address, uint8_t value) {
    (void)cpu;
    if (address != 0xffdc || fifo_count >= sizeof fifo) {
        fifo_fault = 1;
        return;
    }
    fifo[fifo_count++] = value;
}

static int report_with_irq(struct em8051 *cpu, uint8_t *upper, uint8_t axis, unsigned mode,
                           uint16_t site, uint8_t new_axis, uint8_t new_direction) {
    uint8_t *lower = cpu->mLowerData;
    uint8_t pending = lower[0x6a], direction = lower[0x6d];
    uint8_t old_mode = upper[6];
    uint8_t buttons = lower[0x2b];
    uint8_t expected[49] = {axis, 0, 0x35, 0xa7, 0};
    unsigned count = 5;
    unsigned preempt = site != 0xffff;
    if (preempt && mode == 0 && (site == 0x325c || site == 0x3610))
        expected[0] = new_axis;
    if (mode == 2) {
        const uint8_t mode2[49] = {
            1, 0, 0x35, (buttons & 1) | ((buttons >> 2) & 2) | ((buttons << 1) & 4),
            0x0f, 0, lower[0x2f], lower[0x30], lower[0x2d], lower[0x2e],
            0, 0, 0, 0, lower[0x33], lower[0x31], lower[0x34], lower[0x32],
            lower[0x39], lower[0x3a], lower[0x3b], lower[0x3c],
            lower[0x35], lower[0x36], lower[0x37], lower[0x38],
            0, 0, 0, 3, 0xef, 0x14, 0, 0, 0, 0, 0x23, 3, 0x77, 1,
            0, 2, 0, 2, 0, 2, 0, 2, 0
        };
        count = sizeof mode2;
        for (unsigned i = 0; i < count; ++i) expected[i] = mode2[i];
        /* The stock sensor ISR updates 0x2f by one in the opposite direction.
           Its FIFO byte is loaded at 0x230b, before the write at 0x230d. */
        if (preempt && (site == 0x325c || site == 0x227f || site == 0x22f5))
            expected[6] = (uint8_t)(lower[0x2f] - (int8_t)new_direction);
    }
    upper[6] = mode;
    upper[0x12] = 0x35;
    upper[0x13] = 0xa7;
    fifo_count = fifo_fault = 0;
    cpu->xwrite = fifo_write;
    cpu->mSFR[0xf2 - 0x80] &= 0xfe;
    push_to_stack(cpu, 0);
    push_to_stack(cpu, 0x40);
    cpu->mPC = 0x325c;
    unsigned injected = 0, high_seen = 0;
    if (preempt) {
        cpu->mSFR[REG_IE] = 0x84;
        cpu->mSFR[REG_IP] = 4;
        cpu->mSFR[REG_TCON] = 4;
    }
    for (unsigned ticks = 0; ticks < 2000 && cpu->mPC != 0x4000; ++ticks) {
        if (preempt && !injected && cpu->mPC == site && cpu->mTickDelay <= 1) {
            cpu->mSFR[REG_TCON] |= 8;
            injected = 1;
        }
        if (preempt) ram_guard = !(cpu->mInterruptActive & 2);
        tick(cpu);
        if (preempt && (cpu->mInterruptActive & 2)) {
            high_seen = 1;
            cpu->mSFR[REG_TCON] &= 0xf7;
        }
    }
    cpu->xwrite = NULL;
    if (preempt) {
        ram_guard = 1;
        axis = new_axis;
        pending = 0;
        direction = new_direction;
        if (!injected || !high_seen || cpu->mInterruptActive || ram_fault) {
            fprintf(stderr, "report interrupt mode=%u site=%04x injected=%u high=%u active=%u fault=%u\n",
                    mode, site, injected, high_seen, cpu->mInterruptActive, ram_fault);
            return 0;
        }
    }
    if (cpu->mPC != 0x4000 || fifo_fault || fifo_count != count || upper[6] != mode ||
        cpu->mSFR[0xfa - 0x80] != count || !(cpu->mSFR[0xf2 - 0x80] & 1) ||
        cpu->mSFR[REG_SP] != 0xac || upper[0x0b] != axis ||
        lower[0x6a] != pending || lower[0x6d] != direction) {
        fprintf(stderr, "report mode=%u pc=%04x count=%u/%u fault=%u FA=%u F2=%u\n",
                mode, cpu->mPC, fifo_count, count, fifo_fault,
                cpu->mSFR[0xfa - 0x80], cpu->mSFR[0xf2 - 0x80]);
        return 0;
    }
    for (unsigned i = 0; i < count; ++i) {
        if (fifo[i] != expected[i]) {
            fprintf(stderr, "report mode=%u byte=%u actual=%u expected=%u\n",
                    mode, i, fifo[i], expected[i]);
            return 0;
        }
    }
    upper[6] = old_mode;
    /* Restore the IRQ fixture's synthetic caller registers. */
    cpu->mSFR[REG_ACC] = 0x93;
    cpu->mSFR[REG_B] = 0xa6;
    cpu->mSFR[REG_PSW] = 0x80;
    return 1;
}

static int report(struct em8051 *cpu, uint8_t *upper, uint8_t axis, unsigned mode) {
    return report_with_irq(cpu, upper, axis, mode, 0xffff, axis, 0);
}

static int startup(struct em8051 *cpu, uint8_t *upper);

/* Exercise the OEM main-context send, including the axis-load boundary. */
static int preempt_report(unsigned deadzone, unsigned gain, unsigned reverse,
                          unsigned digital, unsigned mode, unsigned pin, uint16_t site) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    ram_guard = ram_fault = 0;
    if (!startup(&cpu, upper)) return 0;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = (uint8_t)(pin ? (int)deadzone : -(int)deadzone);
    cpu.mLowerData[0x6d] = 0;
    upper[0x0b] = 0x95;
    unsigned fixed_analog = !digital && rom[0x1a15] == 0x74 && rom[0x1a16] == 0;
    unsigned positive = mode == 2 && !digital && !fixed_analog ? !pin : pin ^ reverse;
    uint8_t axis = digital ? (positive ? 0x7f : 0x80) :
        (uint8_t)(0x95 + (positive ? (int)gain : -(int)gain));
    ram_guard = 1;
    int ok = report_with_irq(&cpu, upper, 0x95, mode, site, axis, pin ? 1 : 0xff);
    ram_guard = 0;
    if (!ok) fprintf(stderr, "preempt report site=%04x mode=%u pin=%u gain=%u digital=%u\n",
                     site, mode, pin, gain, digital);
    return ok;
}

static unsigned setup_reads;
static uint8_t usb_input[20];
static unsigned usb_input_count;
static uint8_t output_read(struct em8051 *cpu, uint16_t address) {
    (void)cpu;
    if (address != 0xffdc || setup_reads >= usb_input_count) {
        fifo_fault = 1;
        return 0;
    }
    return usb_input[setup_reads++];
}

static int usb_call(struct em8051 *cpu, uint16_t entry) {
    push_to_stack(cpu, 0);
    push_to_stack(cpu, 0x40);
    cpu->mPC = entry;
    for (unsigned ticks = 0; ticks < 5000 && cpu->mPC != 0x4000 && !fifo_fault; ++ticks)
        tick(cpu);
    return cpu->mPC == 0x4000 && !fifo_fault && cpu->mSFR[REG_SP] == 0xac;
}

static int output_report(struct em8051 *cpu, uint8_t *upper, uint8_t axis, unsigned mode) {
    uint8_t *lower = cpu->mLowerData;
    uint8_t pending = lower[0x6a], direction = lower[0x6d], mode_bit = lower[0x26] & 4;
    const uint8_t request[8] = {0x21, 9, 1, 2, 1, 0, mode ? 20 : 10, 0};
    lower[0x26] = (lower[0x26] & 0xfb) | (mode ? 4 : 0);
    for (unsigned i = 0; i < sizeof request; ++i) usb_input[i] = request[i];
    usb_input_count = sizeof request;
    fifo_count = fifo_fault = setup_reads = 0;
    cpu->xread = output_read;
    cpu->xwrite = fifo_write;
    if (!usb_call(cpu, 0x1f83) || setup_reads != 8 || !(lower[0x26] & 2) ||
        upper[0x0b] != axis || lower[0x6a] != pending || lower[0x6d] != direction)
        return 0;
    usb_input_count = mode ? 20 : 10;
    for (unsigned i = 0; i < usb_input_count; ++i) usb_input[i] = (uint8_t)(0xa0 + i);
    fifo_count = fifo_fault = setup_reads = 0;
    cpu->mSFR[0xd4 - 0x80] = 5;
    if (!usb_call(cpu, 0x0043) || setup_reads != usb_input_count || (lower[0x26] & 2) ||
        upper[0x0b] != axis || lower[0x6a] != pending || lower[0x6d] != direction) {
        fprintf(stderr, "output mode=%u pc=%04x reads=%u/%u fault=%u\n",
                mode, cpu->mPC, setup_reads, usb_input_count, fifo_fault);
        return 0;
    }
    cpu->xread = NULL;
    cpu->xwrite = NULL;
    lower[0x26] = (lower[0x26] & 0xfb) | mode_bit;
    cpu->mSFR[REG_ACC] = 0x93;
    cpu->mSFR[REG_B] = 0xa6;
    cpu->mSFR[REG_PSW] = 0x80;
    return 1;
}
static uint8_t setup_read(struct em8051 *cpu, uint16_t address) {
    (void)cpu;
    const uint8_t request[8] = {0x80, 6, 0, 1, 0, 0, 18, 0};
    if (address != 0xffdc || setup_reads >= sizeof request) {
        fifo_fault = 1;
        return 0;
    }
    return request[setup_reads++];
}

static int descriptor(struct em8051 *cpu, uint8_t *upper, uint8_t axis) {
    uint8_t pending = cpu->mLowerData[0x6a], direction = cpu->mLowerData[0x6d];
    fifo_count = fifo_fault = setup_reads = 0;
    cpu->xread = setup_read;
    cpu->xwrite = fifo_write;
    cpu->mSFR[0xd4 - 0x80] = 4;
    push_to_stack(cpu, 0);
    push_to_stack(cpu, 0x40);
    cpu->mPC = 0x0043;
    for (unsigned ticks = 0; ticks < 5000 && cpu->mPC != 0x4000 && !fifo_fault; ++ticks)
        tick(cpu);
    cpu->xread = NULL;
    cpu->xwrite = NULL;
    if (cpu->mPC != 0x4000 || fifo_fault || setup_reads != 8 || fifo_count != 18 ||
        cpu->mSFR[0xf9 - 0x80] != 18 || cpu->mSFR[REG_SP] != 0xac ||
        upper[0x0b] != axis || cpu->mLowerData[0x6a] != pending ||
        cpu->mLowerData[0x6d] != direction) {
        fprintf(stderr, "descriptor pc=%04x reads=%u count=%u fault=%u F9=%u SP=%u\n",
                cpu->mPC, setup_reads, fifo_count, fifo_fault,
                cpu->mSFR[0xf9 - 0x80], cpu->mSFR[REG_SP]);
        return 0;
    }
    for (unsigned i = 0; i < 18; ++i)
        if (fifo[i] != rom[0x427 + i]) return 0;
    cpu->mSFR[REG_ACC] = 0x93;
    cpu->mSFR[REG_B] = 0xa6;
    cpu->mSFR[REG_PSW] = 0x80;
    return 1;
}

static int startup(struct em8051 *cpu, uint8_t *upper) {
    for (unsigned address = 0; address < 128; ++address) {
        cpu->mLowerData[address] = 0xa5;
        upper[address] = 0x5a;
    }
    for (unsigned ticks = 0; ticks < 2000 && cpu->mPC != 0x2375; ++ticks)
        tick(cpu);
    return cpu->mPC == 0x2375 && cpu->mSFR[REG_SP] == 0xac &&
           cpu->mLowerData[0x6a] == 0 && cpu->mLowerData[0x6d] == 0;
}

/* Generic 8051 priority model: high INT1 preempts the low USB IRQ. */
static int nested_usb(unsigned deadzone, unsigned gain, unsigned reverse,
                      unsigned digital, uint16_t site, unsigned pin, int output_mode,
                      uint8_t *output_reference) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    ram_guard = ram_fault = 0;
    if (!startup(&cpu, upper)) return 0;
    if (output_mode >= 0) {
        const uint8_t request[8] = {0x21, 9, 1, 2, 1, 0, output_mode ? 20 : 10, 0};
        cpu.mLowerData[0x26] = (cpu.mLowerData[0x26] & 0xfb) | (output_mode ? 4 : 0);
        for (unsigned i = 0; i < sizeof request; ++i) usb_input[i] = request[i];
        usb_input_count = sizeof request;
        fifo_count = fifo_fault = setup_reads = 0;
        cpu.xread = output_read;
        cpu.xwrite = fifo_write;
        if (!usb_call(&cpu, 0x1f83) || setup_reads != 8 || !(cpu.mLowerData[0x26] & 2)) return 0;
        usb_input_count = output_mode ? 20 : 10;
        for (unsigned i = 0; i < usb_input_count; ++i) usb_input[i] = (uint8_t)(0xa0 + i);
    }
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_B] = 0xa6;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_DPL] = 0x12;
    cpu.mSFR[REG_DPH] = 0x34;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = (uint8_t)(pin ? (int)deadzone : -(int)deadzone);
    cpu.mLowerData[0x6d] = 0;
    upper[0x0b] = 0x95;
    unsigned preempt = site != 0xffff;
    unsigned positive = pin ^ reverse;
    uint8_t expected = digital ? (positive ? 0x7f : 0x80) :
        (uint8_t)(0x95 + (positive ? (int)gain : -(int)gain));
    uint8_t expected_pending = preempt ? 0 : cpu.mLowerData[0x6a];
    uint8_t expected_direction = preempt ? (pin ? 1 : 0xff) : 0;
    if (!preempt) expected = 0x95;
    fifo_count = fifo_fault = setup_reads = 0;
    cpu.xread = output_mode < 0 ? setup_read : output_read;
    cpu.xwrite = fifo_write;
    cpu.mSFR[0xd4 - 0x80] = output_mode < 0 ? 4 : 5;
    cpu.mSFR[REG_IE] = 0x84;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TCON] = 4;
    push_to_stack(&cpu, 0);
    push_to_stack(&cpu, 0x40);
    cpu.mInterruptActive = 1;
    cpu.mPC = 0x0043;
    unsigned injected = 0, high_seen = 0;
    ram_guard = 1;
    for (unsigned ticks = 0; ticks < 5000 && cpu.mPC != 0x4000 && !fifo_fault; ++ticks) {
        if (preempt && !injected && cpu.mPC == site && cpu.mTickDelay <= 1) {
            cpu.mSFR[REG_TCON] |= 8;
            injected = 1;
        }
        ram_guard = !(cpu.mInterruptActive & 2);
        tick(&cpu);
        if (cpu.mInterruptActive & 2) {
            high_seen = 1;
            /* The generic core does not acknowledge edge-triggered INT1. */
            cpu.mSFR[REG_TCON] &= 0xf7;
        }
    }
    ram_guard = 0;
    if (injected != preempt || high_seen != preempt || ram_fault || fifo_fault || cpu.mPC != 0x4000 ||
        cpu.mInterruptActive || cpu.mSFR[REG_SP] != 0xac ||
        cpu.mSFR[REG_ACC] != 0x93 || cpu.mSFR[REG_B] != 0xa6 ||
        cpu.mSFR[REG_PSW] != 0x80 || cpu.mSFR[REG_DPL] != 0x12 ||
        cpu.mSFR[REG_DPH] != 0x34 || upper[0x0b] != expected ||
        cpu.mLowerData[0x6a] != expected_pending || cpu.mLowerData[0x6d] != expected_direction) {
        fprintf(stderr, "nested site=%04x pc=%04x high=%u axis=%u/%u pending=%u direction=%u reads=%u fifo=%u\n",
                site, cpu.mPC, high_seen, upper[0x0b], expected, cpu.mLowerData[0x6a],
                cpu.mLowerData[0x6d], setup_reads, fifo_count);
        return 0;
    }
    if (output_mode < 0) {
        if (setup_reads != 8 || fifo_count != 18 || cpu.mSFR[0xf9 - 0x80] != 18) return 0;
        for (unsigned i = 0; i < 18; ++i)
            if (fifo[i] != rom[0x427 + i]) return 0;
    } else {
        if (setup_reads != usb_input_count || fifo_count || (cpu.mLowerData[0x26] & 2)) return 0;
        /* Compare the entire OEM USB scratch block with a non-preempted transaction. */
        for (unsigned address = 0x45; address <= 0x5c; ++address) {
            if (!preempt) output_reference[address - 0x45] = cpu.mLowerData[address];
            else if (output_reference[address - 0x45] != cpu.mLowerData[address]) {
                fprintf(stderr, "nested Output mode=%d site=%04x RAM=%02x actual=%02x expected=%02x\n",
                        output_mode, site, address, cpu.mLowerData[address], output_reference[address - 0x45]);
                return 0;
            }
        }
    }
    return 1;
}


/* Inject a qualified INT1 edge at instruction boundaries of the atomic Timer0. */
static int timer_race(unsigned deadzone, unsigned gain, unsigned reverse,
                      unsigned digital, unsigned branch, unsigned pin,
                      unsigned count, uint16_t site, unsigned enabled,
                      uint8_t result[3], uint8_t *visited) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    ram_guard = ram_fault = 0;
    if (!startup(&cpu, upper)) return 0;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_B] = 0xa6;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_DPL] = 0x12;
    cpu.mSFR[REG_DPH] = 0x34;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mLowerData[0x42] = count;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = (uint8_t)(pin ? (int)deadzone : -(int)deadzone);
    cpu.mLowerData[0x6d] = pin ? 0xff : 1;
    upper[0x0b] = 0x95;
    const uint8_t original_ie = enabled ? 0x86 : 0x82;
    cpu.mSFR[REG_IE] = original_ie;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TCON] = 4;
    push_to_stack(&cpu, 0);
    push_to_stack(&cpu, 0x40);
    cpu.mInterruptActive = 1;
    cpu.mPC = 0x000b;
    unsigned injected = 0, high_seen = 0;
    for (unsigned ticks = 0; ticks < 2000 && (cpu.mPC != 0x4000 || (enabled && !high_seen)); ++ticks) {
        if (visited && (cpu.mInterruptActive & 1) && cpu.mPC >= 0x2c82 &&
            cpu.mPC < 0x2d02 && cpu.mTickDelay <= 1)
            visited[cpu.mPC - 0x2c82] = 1;
        if (!injected && cpu.mPC == site && cpu.mTickDelay <= 1) {
            cpu.mSFR[REG_TCON] |= 8;
            injected = 1;
        }
        tick(&cpu);
        if (cpu.mInterruptActive & 2) {
            high_seen = 1;
            cpu.mSFR[REG_TCON] &= 0xf7;
        }
    }
    if (injected != (site != 0xffff) || high_seen != enabled || cpu.mPC != 0x4000 || cpu.mInterruptActive ||
        cpu.mSFR[REG_SP] != 0xac || cpu.mSFR[REG_ACC] != 0x93 ||
        cpu.mSFR[REG_B] != 0xa6 || cpu.mSFR[REG_PSW] != 0x80 ||
        cpu.mSFR[REG_IE] != original_ie || cpu.mSFR[REG_DPL] != 0x12 || cpu.mSFR[REG_DPH] != 0x34) {
        fprintf(stderr, "timer race branch=%u site=%04x pc=%04x injected=%u high=%u SP=%02x\n",
                branch, site, cpu.mPC, injected, high_seen, cpu.mSFR[REG_SP]);
        return 0;
    }
    result[0] = upper[0x0b];
    result[1] = cpu.mLowerData[0x6a];
    result[2] = cpu.mLowerData[0x6d];
    if (!enabled && injected && !(cpu.mSFR[REG_TCON] & 8)) {
        fprintf(stderr, "disabled INT1 lost pending flag\n");
        return 0;
    }
    if (enabled && site > 0x2c82 && !digital) {
        unsigned accepted;
        cpu.mSFR[REG_IE] = 0;
        for (unsigned n = 2; n <= deadzone + 1; ++n) {
            if (!irq(&cpu, 0x35b7, !pin, &accepted) || accepted ||
                !irq(&cpu, 0x19a8, pin, &accepted) || accepted != (n == deadzone + 1)) {
                fprintf(stderr, "post-timeout gate site=%04x pulse=%u accepted=%u\n", site, n, accepted);
                return 0;
            }
        }
    }
    return 1;
}

/* Discover the actual instruction boundaries of every independent-hold arm. */
static int independent_hold_races(unsigned deadzone, unsigned reverse) {
    unsigned cases = 0;
    unsigned hold = rom[0x2cb3];
    unsigned long_hold = rom[0x2c8b] == 0x30;
    const unsigned counts[] = {0, hold ? hold - 1 : 1, hold, hold < 255 ? hold + 1 : 255, 30, 31, 32, 255};
    for (unsigned branch = 0; branch < 2; ++branch)
        for (unsigned pin = 0; pin < 2; ++pin)
            for (unsigned c = 0; c < sizeof counts / sizeof *counts; ++c) {
                unsigned count = counts[c];
                uint8_t visited[128] = {0}, state[3];
                if (!timer_race(deadzone, 1, reverse, 1, branch, pin, count,
                                0xffff, 0, state, visited)) return 0;
                uint8_t step = pin ? 1 : 255;
                uint8_t pending = (uint8_t)(pin ? (int)deadzone : -(int)deadzone);
                uint8_t direction = pin ? 255 : 1;
                uint8_t axis = branch && (long_hold ? count >= hold : count == hold) ? 0 : 0x95;
                unsigned clears_gate = branch && long_hold ? (count == 31 || count >= hold) : count >= 31;
                if (clears_gate) pending = direction = 0;
                if (state[0] != axis || state[1] != pending || state[2] != direction) return 0;
                for (unsigned offset = 0; offset < sizeof visited; ++offset) {
                    if (!visited[offset]) continue;
                    uint16_t site = 0x2c82 + offset;
                    for (unsigned enabled = 0; enabled < 2; ++enabled) {
                        if (!timer_race(deadzone, 1, reverse, 1, branch, pin, count,
                                        site, enabled, state, NULL)) return 0;
                        unsigned accept = enabled && (site == 0x2c82 || !clears_gate);
                        uint8_t expected_axis = accept ? ((pin ^ reverse) ? 0x7f : 0x80) : axis;
                        uint8_t expected_pending = accept ? 0 : (enabled ? step : pending);
                        uint8_t expected_direction = accept ? step : direction;
                        if (state[0] != expected_axis || state[1] != expected_pending ||
                            state[2] != expected_direction) {
                            fprintf(stderr, "independent hold race branch=%u count=%u pin=%u site=%04x enabled=%u axis=%02x/%02x pending=%02x/%02x direction=%02x/%02x\n",
                                    branch, count, pin, site, enabled, state[0], expected_axis,
                                    state[1], expected_pending, state[2], expected_direction);
                            return 0;
                        }
                        ++cases;
                    }
                }
            }
    printf("PASS %u specialized independent-hold Timer0/INT1 boundary cases\n", cases);
    return 1;
}

static int run(unsigned deadzone, unsigned gain, unsigned reverse, unsigned digital, unsigned first) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    ram_guard = ram_fault = 0;
    if (!startup(&cpu, upper)) return 0;
    ram_guard = 1;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_B] = 0xa6;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mLowerData[0x21] = 1;
    upper[0x0b] = 0x95;
    uint8_t axis = 0x95;
    int pending = 0, direction = 0;
    unsigned previous = first, accepted, rng = 0x12345678;
    for (unsigned n = 0; n < 4096; ++n) {
        unsigned pin;
        if (n < 512) pin = first ^ (n & 1);
        else if (n < 2048) pin = first ^ (((n - 512) / 256) & 1);
        else {
            rng = rng * 1664525u + 1013904223u;
            pin = rng >> 31;
        }
        /* Expire each Timer0 arm with pending and direction live. */
        if (n && n % 257 == 0) {
            unsigned branch = (n / 257) & 1;
            cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
            unsigned independent = digital;
            unsigned long_hold = digital && rom[0x2c8b] == 0x30;
            unsigned count = branch && (!independent || long_hold) ? rom[0x2cb3] : 31;
            for (unsigned i = 0; i <= count; ++i) {
                /* Direct ISR injection represents an overflow, not a rearm. */
                cpu.mSFR[REG_TH0] = cpu.mSFR[REG_TL0] = 0;
                if (!irq(&cpu, 0x2c82, previous, &accepted) || accepted) return 0;
                if (independent && !long_hold && branch && i == rom[0x2cb3]) {
                    if (upper[0x0b] || cpu.mLowerData[0x6a] != (uint8_t)pending ||
                        cpu.mLowerData[0x6d] != (uint8_t)direction) return 0;
                }
                if (long_hold && branch && i == 31 && i < count) {
                    if (upper[0x0b] != axis || cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d]) return 0;
                }
            }
            if (cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d]) return 0;
            pending = direction = 0;
            if (branch && digital) axis = 0;
            if (upper[0x0b] != axis) return 0;
        }
        if (n && (!irq(&cpu, 0x35b7, !previous, &accepted) || accepted)) return 0;
        int step = pin ? 1 : -1;
        pending += step;
        unsigned expected = pending && (direction == (pending > 0 ? 1 : -1) ||
                                          abs(pending) > (int)deadzone);
        if (expected) {
            direction = pending > 0 ? 1 : -1;
            pending = 0;
            if (digital) axis = (pin ^ reverse) ? 0x7f : 0x80;
            else axis = (uint8_t)(axis + ((pin ^ reverse) ? (int)gain : -(int)gain));
        }
        if (!irq(&cpu, 0x19a8, pin, &accepted) || accepted != expected ||
            upper[0x0b] != axis || cpu.mLowerData[0x6a] != (uint8_t)pending ||
            cpu.mLowerData[0x6d] != (uint8_t)direction) {
            fprintf(stderr, "n=%u pin=%u accepted=%u/%u axis=%u/%u pending=%d/%d direction=%d/%d\n",
                    n, pin, accepted, expected, upper[0x0b], axis,
                    (int8_t)cpu.mLowerData[0x6a], pending, (int8_t)cpu.mLowerData[0x6d], direction);
            return 0;
        }
        if (!irq(&cpu, 0x19a8, pin, &accepted) || accepted ||
            !irq(&cpu, 0x35b7, pin, &accepted) || accepted ||
            !irq(&cpu, 0x19a8, pin, &accepted) || accepted ||
            upper[0x0b] != axis || cpu.mLowerData[0x6a] != (uint8_t)pending ||
            cpu.mLowerData[0x6d] != (uint8_t)direction) return 0;
        if (n % 17 == 0 &&
            (!report(&cpu, upper, axis, 0) || !report(&cpu, upper, axis, 2))) return 0;
        if (n % 113 == 0 &&
            (!descriptor(&cpu, upper, axis) ||
             !output_report(&cpu, upper, axis, (n / 113) & 1))) return 0;
        previous = pin;
    }
    ram_guard = 0;
    return !ram_fault;
}

int main(int argc, char **argv) {
    if (argc != 6) return 2;
    FILE *file = fopen(argv[1], "rb");
    if (!file || fread(rom, 1, sizeof rom, file) != sizeof rom) return 2;
    fclose(file);
    for (unsigned first = 0; first < 2; ++first)
        if (!run(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]), first)) return 3;
    const uint16_t sites[] = {0x2456, 0x245c, 0x24bb, 0x3686, 0x3687, 0x368a};
    for (unsigned i = 0; i < sizeof sites / sizeof sites[0]; ++i)
        for (unsigned pin = 0; pin < 2; ++pin)
            if (!nested_usb(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]), sites[i], pin, -1, NULL)) return 4;
    const uint16_t output_sites[] = {0x24c0, 0x26bb, 0x3686, 0x3687, 0x368a, 0x2758};
    for (unsigned pin = 0; pin < 2; ++pin) {
        for (int mode = 0; mode < 2; ++mode) {
            uint8_t reference[0x5c - 0x45 + 1];
            if (!nested_usb(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]), 0xffff, pin, mode, reference)) return 5;
            for (unsigned i = 0; i < sizeof output_sites / sizeof output_sites[0]; ++i)
                if (!nested_usb(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]), output_sites[i], pin, mode, reference)) return 5;
        }
    }
    const uint16_t report_sites[2][6] = {
        {0x325c, 0x3610, 0x3611, 0x3614, 0x361a, 0x3270},
        {0x325c, 0x227f, 0x22f5, 0x230d, 0x236c, 0x3270}
    };
    for (unsigned mode = 0; mode < 2; ++mode)
        for (unsigned pin = 0; pin < 2; ++pin)
            for (unsigned i = 0; i < 6; ++i)
                if (!preempt_report(atoi(argv[2]), atoi(argv[3]), atoi(argv[4]), atoi(argv[5]),
                                    mode * 2, pin, report_sites[mode][i])) return 6;

    if (atoi(argv[5])) {
        if (!independent_hold_races(atoi(argv[2]), atoi(argv[4]))) return 7;
        puts("PASS independent-hold signed pulse/early release/idle reset and 964 OEM FIFO reports, 74 EP0 descriptors, 74 Output SET transfers, 60 USB/INT1 interleavings");
        return 0;
    }

    unsigned cases = 0;
    unsigned deadzone = atoi(argv[2]), gain = atoi(argv[3]), reverse = atoi(argv[4]);
    for (unsigned branch = 0; branch < 2; ++branch)
        for (unsigned pin = 0; pin < 2; ++pin) {
            unsigned count = branch ? rom[0x2cb3] : 31;
            uint8_t visited[128] = {0}, state[3];
            if (!timer_race(deadzone, gain, reverse, 0, branch, pin, count,
                            0xffff, 0, state, visited)) return 7;
            for (unsigned i = 0; i < sizeof visited; ++i) {
                if (!visited[i]) continue;
                uint16_t site = 0x2c82 + i;
                for (unsigned enabled = 0; enabled < 2; ++enabled) {
                    if (!timer_race(deadzone, gain, reverse, 0, branch, pin, count,
                                    site, enabled, state, NULL)) return 7;
                    uint8_t moved = (uint8_t)(0x95 + ((pin ^ reverse) ? (int)gain : -(int)gain));
                    uint8_t step = pin ? 1 : 0xff;
                    unsigned before = enabled && site == 0x2c82;
                    uint8_t expected_axis = before ? moved : 0x95;
                    uint8_t expected_pending = enabled && !before ? step : 0;
                    uint8_t expected_direction = before ? step : 0;
                    if (state[0] != expected_axis || state[1] != expected_pending ||
                        state[2] != expected_direction) {
                        fprintf(stderr, "unexpected timer race branch=%u pin=%u site=%04x enabled=%u axis=%02x/%02x pending=%02x/%02x direction=%02x/%02x\n",
                                branch, pin, site, enabled, state[0], expected_axis,
                                state[1], expected_pending, state[2], expected_direction);
                        return 7;
                    }
                    ++cases;
                }
            }
        }
    printf("PASS %u modeled atomic Timer0/INT1 interleavings and disabled-INT1 cases\n", cases);
    puts("PASS 24 modeled INT1 preemptions during normal and mode-2 FIFO send");
    puts("PASS 8192 signed pulse samples, duplicate IRQ, Timer0 reset, 964 OEM FIFO reports, 74 EP0 descriptors, 74 Output SET transfers and protected TT RAM access");
    puts("PASS 12 modeled high INT1 preemptions during USB descriptor IRQ and SETUP FIFO read");
    puts("PASS 24 modeled high INT1 preemptions during USB Output IRQ and data FIFO read");
    return 0;
}
"""


def instrument_ram_access(source):
    """Instrument only the temporary emulator copy, including same-value writes."""
    header = '#include "emu8051.h"\n'
    if source.count(header) != 1:
        raise ValueError("unexpected emulator header")
    source = source.replace(header, header +
                            "extern void observe_tt_ram(struct em8051 *, uint8_t, unsigned);\n")
    for name, write in (("read_mem", 0), ("read_mem_indir", 0),
                        ("write_mem", 1), ("write_mem_indir", 1)):
        arguments = "struct em8051 *aCPU, uint8_t aAddress"
        if write:
            arguments += ", uint8_t value"
        signature = f"{name}({arguments})\n{{\n"
        if source.count(signature) != 1:
            raise ValueError(f"unexpected emulator function: {name}")
        source = source.replace(signature, signature +
                                f"    observe_tt_ram(aCPU, aAddress, {write});\n")
    return source


class OEMTTAngularCPU(unittest.TestCase):
    def test_emitted_hex(self):
        gcc = shutil.which("gcc")
        emulator = Path(__file__).resolve().parents[2] / "work/emu8051"
        if not gcc or not emulator.is_dir():
            self.skipTest("GCC and OEM emulator source required")
        builder = Path(__file__).resolve().parents[1] / "build_fixed_oem_profile.py"
        stock = parse_hex(STOCK)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "angular.c"
            fixture.write_text(FIXTURE, encoding="ascii")
            runner = root / "angular.exe"
            opcodes = root / "opcodes.c"
            opcodes.write_text(instrument_ram_access(
                (emulator / "opcodes.c").read_text(encoding="utf-8")), encoding="utf-8")
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(fixture),
                            str(opcodes), *(str(emulator / name) for name in ("core.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            boot_runner = root / "boot.exe"
            work = emulator.parent
            subprocess.run([gcc, "-O2", "-I" + str(work), "-I" + str(emulator),
                            str(work / "qa-stock-boot-i2c/probe.c"),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(boot_runner)], check=True, capture_output=True)
            stock_code = root / "stock.bin"
            stock_code.write_bytes(bytes(stock.get(i, 255) for i in range(65536)))
            integrated_profiles = ((12, 2, False, False, None), (12, 1, True, True, 10))
            for deadzone, gain, reverse, digital, hold in (
                *integrated_profiles,
                (1, 1, False, False, None), (2, 10, True, False, None),
                (12, 5, False, False, None), (50, 10, True, False, None),
                (12, 1, False, True, None), (12, 1, False, True, 30), (12, 1, False, True, 2),
                (1, 1, True, True, 1), (50, 1, True, True, 10),
                (12, 1, False, True, 31), (1, 1, True, True, 32), (50, 1, True, True, 255), (50, 1, True, True, 30),
                (1, 1, True, True, 30), (50, 1, False, True, 30),
                (1, 10, True, False, None), (50, 1, False, False, None),
                *((dz, 1, rev, True, 0) for dz in (1, 12, 50) for rev in (False, True)),
            ):
                with self.subTest(deadzone=deadzone, gain=gain, reverse=reverse, digital=digital, hold=hold):
                    output = root / "test_angular_offline.hex"
                    command = [sys.executable, str(builder), "--mode", "digital" if digital else "analog",
                               "--gain", str(gain), "--deadzone-pulses", str(deadzone), str(output)]
                    if reverse:
                        command.append("--reverse")
                    if digital and hold is not None:
                        command.extend(("--hold-ticks", str(hold)))
                    subprocess.run(command, check=True, capture_output=True)
                    data = parse_hex(output)
                    self.assertEqual(data.keys(), stock.keys())
                    for start, end in ((0x227F, 0x2374), (0x325C, 0x3270), (0x360E, 0x3622), (0x251A, 0x252A)):
                        self.assertEqual([data[i] for i in range(start, end)], [stock[i] for i in range(start, end)])
                    report = json.loads(output.with_suffix(".json").read_text(encoding="utf-8"))
                    self.assertEqual(report["additional_recorded_bytes"], 0)
                    self.assertEqual(report["app_recorded_bytes"], 14230)
                    self.assertEqual(report["app_limit_bytes"], 0x3f40)
                    self.assertEqual(report["angular_gate_additional_state_bytes"], 0)
                    self.assertFalse(report["angular_gate_indirect_ram_ownership_qualified"])
                    self.assertFalse(report["flash_ready"])
                    self.assertTrue(report["independent_rom_gate"]["pass"])
                    self.assertEqual(report["independent_rom_gate"]["added_bytes"], 0)
                    image = bytearray([255]) * 65536
                    for address, value in data.items():
                        image[address] = value
                    if deadzone == 12:
                        transmitted = test_updater_parser_cpu.UpdaterParserInstructionTest.assert_updater_roundtrip(
                            self, output, data)
                    if (deadzone, gain, reverse, digital, hold) in integrated_profiles:
                        eeprom = root / "eeprom.bin"
                        context = root / ("digital-context.bin" if digital else "analog-context.bin")
                        updated = root / "updated.bin"
                        eeprom.write_bytes(transmitted)
                        boot = subprocess.run([str(boot_runner), str(stock_code), str(eeprom),
                                               "165", "0", "97", "0", str(context), str(updated)],
                                              capture_output=True, text=True, timeout=60)
                        self.assertEqual(boot.returncode, 0, boot.stdout + boot.stderr)
                        evidence = json.loads(boot.stdout)
                        self.assertEqual(evidence["bus_faults"], 0)
                        self.assertEqual(evidence["resume_pc"], 0x1C78)
                        mapped = context.read_bytes()[384:384 + 65536]
                        self.assertEqual(mapped[:0x3F40], image[:0x3F40])
                        self.assertEqual(len(mapped), len(image))
                        image = mapped
                    binary = root / "profile.bin"
                    binary.write_bytes(image)
                    result = subprocess.run([str(runner), str(binary), str(deadzone), str(gain),
                                             str(int(reverse)), str(int(digital))],
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    print(result.stdout.strip())

if __name__ == "__main__":
    unittest.main()
