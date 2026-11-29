"""Differentially verify atomic Timer0 against the OEM fixed ISR."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from build_fixed_oem_profile import build
from rom_gate import parse_hex


FIXTURE = r"""
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "emu8051.h"

static uint8_t stock[65536], candidate[65536];
static unsigned exceptions, max_mask, max_stack, max_native, max_atomic, digital_mode;
static unsigned idle_deadzone = 12, idle_reverse;

static void fault(struct em8051 *cpu, int code) {
    (void)cpu;
    (void)code;
    ++exceptions;
}

struct snapshot {
    uint8_t lower[128], upper[128], sfr[128];
    unsigned ticks, mask, stack;
};

static int execute(uint8_t *rom, unsigned branch, unsigned count,
                   unsigned mode, unsigned pin, unsigned previous,
                   unsigned ie, unsigned sp, struct snapshot *out) {
    uint8_t upper[128], xram[256] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    for (unsigned i = 0; i < 128; ++i) {
        cpu.mLowerData[i] = (uint8_t)(i * 17 + 31);
        upper[i] = (uint8_t)(i * 23 + 17);
    }
    cpu.mLowerData[0x42] = count;
    cpu.mLowerData[0x23] = previous ? 2 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_B] = 0x6c;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[REG_IE] = ie;
    cpu.mSFR[REG_TCON] = 4;
    cpu.mSFR[REG_SP] = sp;
    upper[6] = mode;
    cpu.except = fault;
    exceptions = 0;
    push_to_stack(&cpu, 0);
    push_to_stack(&cpu, 0x40);
    cpu.int_a[0] = cpu.mSFR[REG_ACC];
    cpu.int_psw[0] = cpu.mSFR[REG_PSW];
    cpu.int_sp[0] = cpu.mSFR[REG_SP];
    cpu.mInterruptActive = 1;
    cpu.mPC = 0x000b;
    unsigned mask = 0, peak = 2, ticks = 0;
    while (cpu.mPC != 0x4000 && ticks < 500) {
        tick(&cpu);
        ++ticks;
        if (ie & 0x80 && !(cpu.mSFR[REG_IE] & 0x80)) ++mask;
        if (cpu.mSFR[REG_SP] >= sp && cpu.mSFR[REG_SP] - sp > peak)
            peak = cpu.mSFR[REG_SP] - sp;
    }
    if (exceptions || cpu.mPC != 0x4000 || cpu.mInterruptActive ||
        cpu.mSFR[REG_SP] != sp || cpu.mSFR[REG_IE] != ie) {
        fprintf(stderr, "execute failure pc=%04x SP=%02x IE=%02x exceptions=%u\n", cpu.mPC, cpu.mSFR[REG_SP], cpu.mSFR[REG_IE], exceptions);
        return 0;
    }
    memcpy(out->lower, cpu.mLowerData, 128);
    memcpy(out->upper, upper, 128);
    memcpy(out->sfr, cpu.mSFR, 128);
    out->ticks = ticks;
    out->mask = mask;
    out->stack = peak;
    return 1;
}

/* Synthetic INT1 request bursts: the generic core exposes one pending bit.
   No claim is made about physical sensor qualification or clock frequency. */
struct burst_result {
    unsigned serviced, merged, masked_merges, max_latency;
};

static int burst(uint8_t *rom, unsigned branch, unsigned expiry, unsigned pin, unsigned phase,
                 unsigned interval, struct burst_result *out) {
    enum { EDGES = 16 };
    uint8_t upper[128] = {0}, xram[256] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.except = fault;
    exceptions = 0;
    for (unsigned i = 0; i < 2000 && cpu.mPC != 0x2375; ++i) tick(&cpu);
    if (cpu.mPC != 0x2375 || cpu.mSFR[REG_SP] != 0xac || exceptions) return 0;
    rom[0x4000] = 0x80;
    rom[0x4001] = 0xfe; /* Idle test caller, outside the emitted HEX. */
    cpu.mPC = 0x4000;
    cpu.mTickDelay = 1;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_IE] = 0x86;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TCON] = 0x24;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    unsigned limit = branch ? rom[rom[0x2c83] == 0xa8 ? 0x2cb3 : 0x2cb1] : 31;
    cpu.mLowerData[0x42] = limit ? limit - !expiry : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    unsigned sent = 0, pending_since = 0, timer_seen = 0;
    for (unsigned i = 0; i < phase + EDGES * interval + 2000; ++i) {
        if (sent < EDGES && i == phase + sent * interval) {
            if (cpu.mSFR[REG_TCON] & 8) {
                ++out->merged;
                if (!(cpu.mSFR[REG_IE] & 0x80)) ++out->masked_merges;
            } else {
                pending_since = i;
            }
            cpu.mSFR[REG_TCON] |= 8;
            ++sent;
        }
        unsigned high = cpu.mInterruptActive & 2;
        unsigned masked = !(cpu.mSFR[REG_IE] & 0x80);
        /* The fixture injects the sole Timer0 expiration explicitly.
           Suppress additional autonomous timer expirations during the burst. */
        cpu.mSFR[REG_TCON] &= 0xaf;
        tick(&cpu);
        if (cpu.mInterruptActive & 1) timer_seen = 1;
        if (!high && (cpu.mInterruptActive & 2)) {
            if (masked || !(cpu.mSFR[REG_TCON] & 8)) return 0;
            ++out->serviced;
            unsigned latency = i - pending_since;
            if (latency > out->max_latency) out->max_latency = latency;
            cpu.mSFR[REG_TCON] &= 0xf7; /* Generic core omits INT1 acknowledge. */
        }
        if (sent == EDGES && timer_seen && !cpu.mInterruptActive &&
            !(cpu.mSFR[REG_TCON] & 8) && cpu.mPC == 0x4000) {
            return !exceptions && out->serviced + out->merged == EDGES &&
                   cpu.mSFR[REG_SP] == 0xac && cpu.mSFR[REG_IE] == 0x86 &&
                   cpu.mSFR[REG_ACC] == 0x93 && cpu.mSFR[REG_PSW] == 0x80;
        }
    }
    return 0;
}

static int burst_sweep(void) {
    unsigned last_loss[2] = {0}, cases_total = 0, masked_total = 0;
    for (unsigned interval = 1; interval <= 256; ++interval) {
        if (interval > 96 && interval != 128 && interval != 256) continue;
        struct burst_result totals[2] = {{0}};
        unsigned cases = 0;
        for (unsigned branch = 0; branch < 2; ++branch)
            for (unsigned expiry = 0; expiry < 2; ++expiry)
                for (unsigned pin = 0; pin < 2; ++pin)
                    for (unsigned phase = 0; phase < 64; ++phase) {
                        for (unsigned atomic = 0; atomic < 2; ++atomic) {
                            struct burst_result row = {0};
                            if (!burst(atomic ? candidate : stock, branch, expiry, pin, phase, interval, &row)) {
                                fprintf(stderr, "burst failure atomic=%u branch=%u expiry=%u pin=%u phase=%u interval=%u\n",
                                        atomic, branch, expiry, pin, phase, interval);
                                return 0;
                            }
                            totals[atomic].serviced += row.serviced;
                            totals[atomic].merged += row.merged;
                            totals[atomic].masked_merges += row.masked_merges;
                            if (row.max_latency > totals[atomic].max_latency)
                                totals[atomic].max_latency = row.max_latency;
                        }
                        ++cases;
                    }
        if (totals[0].masked_merges || (interval == 1 && !totals[1].masked_merges) ||
            (interval >= 96 && (totals[0].merged || totals[1].merged))) return 0;
        for (unsigned atomic = 0; atomic < 2; ++atomic)
            if (totals[atomic].merged) last_loss[atomic] = interval;
        cases_total += cases * 2;
        masked_total += totals[1].masked_merges;
        if (interval == 1 || interval == 16 || interval == 32 || interval == 48 ||
            interval == 64 || interval == 96 || interval == 128 || interval == 256)
            printf("PASS burst interval=%u model ticks; %u cases/image; native/atomic merged=%u/%u; atomic masked merges=%u; max pending latency=%u/%u\n",
                   interval, cases, totals[0].merged, totals[1].merged,
                   totals[1].masked_merges, totals[0].max_latency, totals[1].max_latency);
    }
    printf("PASS %u burst executions; %u synthetic requests; last tested merged interval native/atomic=%u/%u model ticks; atomic masked merges=%u\n",
           cases_total, cases_total * 16, last_loss[0], last_loss[1], masked_total);
    return 1;
}


/* Let the generic 16-bit Timer1 count the OEM E0C0 reload naturally.
   Sensor requests and P3 levels are still synthetic, Timer0 is injected once. */
static int timed_qualification(uint8_t *rom, unsigned atomic, unsigned branch,
                               unsigned expiry, unsigned pin, unsigned phase,
                               unsigned interval, unsigned *qualified_out,
                               unsigned *accepted_out, unsigned *timer_out) {
    enum { EDGES = 16 };
    uint8_t upper[128] = {0}, xram[256] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.except = fault;
    exceptions = 0;
    for (unsigned i = 0; i < 2000 && cpu.mPC != 0x2375; ++i) tick(&cpu);
    if (cpu.mPC != 0x2375 || cpu.mSFR[REG_SP] != 0xac || exceptions) return 0;
    rom[0x4000] = 0x80;
    rom[0x4001] = 0xfe;
    cpu.mPC = 0x4000;
    cpu.mTickDelay = 1;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_IE] = 0x8e;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TMOD] = 0x11; /* OEM initialization at 28B3. */
    cpu.mSFR[REG_TCON] = 0x24;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    unsigned limit = branch ? rom[rom[0x2c83] == 0xa8 ? 0x2cb3 : 0x2cb1] : 31;
    cpu.mLowerData[0x42] = limit ? limit - !expiry : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = cpu.mLowerData[0x6d] = 0;
    upper[6] = digital_mode;
    upper[0x0b] = 0x95;
    unsigned sent = 0, serviced = 0, qualified = 0, accepted = 0, timer = 0;
    for (unsigned i = 0; i < phase + EDGES * interval + 10000; ++i) {
        if (sent < EDGES && i == phase + sent * interval) {
            if (cpu.mSFR[REG_TCON] & 8) return 0;
            cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
            cpu.mSFR[REG_TCON] |= 8;
            ++sent;
        }
        /* Move P3.4 away from the sampled direction after the ISR, as in
           the independent OEM Timer1 qualification regression. */
        if (sent && i == phase + (sent - 1) * interval + 256)
            cpu.mSFR[REG_P3] = pin ? 0 : 0x10;
        cpu.mSFR[REG_TCON] &= 0xef; /* Isolate one Timer0 IRQ; keep TR1 running. */
        unsigned high = cpu.mInterruptActive & 2;
        unsigned masked = !(cpu.mSFR[REG_IE] & 0x80);
        uint16_t pc = cpu.mPC;
        unsigned executes = cpu.mTickDelay <= 1;
        tick(&cpu);
        if (!high && (cpu.mInterruptActive & 2)) {
            if (masked || !(cpu.mSFR[REG_TCON] & 8)) return 0;
            ++serviced;
            cpu.mSFR[REG_TCON] &= 0xf7;
        }
        if (executes && cpu.mPC != pc) {
            if (pc == 0x19cf) ++qualified;
            if (pc == (atomic ? 0x1a15 : 0x1a13) ||
                pc == (atomic ? 0x1ab5 : 0x1ab3)) ++accepted;
            if (pc == 0x35b7) ++timer;
        }
        if (sent == EDGES && i > phase + (EDGES - 1) * interval + 256 &&
            !cpu.mInterruptActive && !(cpu.mSFR[REG_TCON] & 0xc8) &&
            cpu.mPC == 0x4000) {
            *qualified_out = qualified;
            *accepted_out = accepted;
            *timer_out = timer;
            if (exceptions || serviced != EDGES || accepted > qualified ||
                cpu.mSFR[REG_SP] != 0xac || cpu.mSFR[REG_IE] != 0x8e ||
                cpu.mSFR[REG_ACC] != 0x93 || cpu.mSFR[REG_PSW] != 0x80)
                return 0;
            if (interval >= 8200 &&
                (qualified != EDGES || accepted != (atomic ? EDGES - 12 : EDGES) ||
                 timer != EDGES))
                return 0;
            if (phase == 96 && interval >= 8200) {
                uint8_t expected_axis = digital_mode ? (pin ? 0x7f : 0x80) :
                    (uint8_t)(0x95 + (pin ? (int)accepted : -(int)accepted));
                if (upper[0x0b] != expected_axis) return 0;
            }
            return 1;
        }
    }
    return 0;
}

static int timed_sweep(void) {
    const unsigned intervals[] = {4000, 7900, 8000, 8050, 8200, 10000};
    const unsigned phases[] = {0, 8, 24, 40, 64, 96};
    unsigned cases = 0;
    for (unsigned n = 0; n < sizeof intervals / sizeof intervals[0]; ++n) {
        unsigned totals[2][3] = {{0}};
        for (unsigned branch = 0; branch < 2; ++branch)
            for (unsigned expiry = 0; expiry < 2; ++expiry)
                for (unsigned pin = 0; pin < 2; ++pin)
                    for (unsigned p = 0; p < sizeof phases / sizeof phases[0]; ++p)
                        for (unsigned atomic = 0; atomic < 2; ++atomic) {
                            unsigned q = 0, a = 0, t = 0;
                            if (!timed_qualification(atomic ? candidate : stock, atomic,
                                                     branch, expiry, pin, phases[p],
                                                     intervals[n], &q, &a, &t)) {
                                fprintf(stderr, "timed qualification failure atomic=%u branch=%u expiry=%u pin=%u phase=%u interval=%u qualified=%u accepted=%u timer=%u\n",
                                        atomic, branch, expiry, pin, phases[p], intervals[n], q, a, t);
                                return 0;
                            }
                            totals[atomic][0] += q;
                            totals[atomic][1] += a;
                            totals[atomic][2] += t;
                            ++cases;
                        }
        printf("PASS Timer1 interval=%u model ticks; native/atomic qualified=%u/%u accepted=%u/%u Timer1=%u/%u\n",
               intervals[n], totals[0][0], totals[1][0], totals[0][1], totals[1][1],
               totals[0][2], totals[1][2]);
    }
    printf("PASS %u autonomous Timer1 qualification bursts; %u sensor requests\n", cases, cases * 16);
    return 1;
}


/* Two separated motion bursts with both OEM timers running. */
static int idle_restart(uint8_t *rom, unsigned atomic, unsigned branch,
                        unsigned pin, unsigned interval, unsigned reverse_second, unsigned early_restart) {
    const unsigned EDGES = idle_deadzone + 4;
    uint8_t upper[128] = {0}, xram[256] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.except = fault;
    exceptions = 0;
    for (unsigned i = 0; i < 2000 && cpu.mPC != 0x2375; ++i) tick(&cpu);
    if (cpu.mPC != 0x2375 || cpu.mSFR[REG_SP] != 0xac || exceptions) return 0;
    rom[0x4000] = 0x80;
    rom[0x4001] = 0xfe;
    cpu.mPC = 0x4000;
    cpu.mTickDelay = 1;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_IE] = 0x8e;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TMOD] = 0x11;
    cpu.mSFR[REG_TCON] = 4;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = cpu.mLowerData[0x6d] = 0;
    upper[6] = digital_mode;
    upper[0x0b] = 0x95;
    unsigned hold = rom[atomic ? 0x2cb3 : 0x2cb1];
    unsigned independent = atomic && digital_mode && rom[0x2c8b] == 0x80 && branch;
    unsigned long_hold = atomic && digital_mode && rom[0x2c8b] == 0x30 && branch;
    unsigned accepted_per_burst = atomic ? 4 : EDGES;
    unsigned count = 0, serviced = 0, qualified = 0, accepted = 0, t0 = 0, t1 = 0;
    unsigned next_edge = 96, last_edge = 0, restart = 0, deadline = 0;
    unsigned idle_ticks = branch && !independent ? hold : 31;
    if (atomic && digital_mode && branch && idle_ticks < 31) idle_ticks = 31;
    unsigned gap = 8000 + idle_ticks * 32000 + (hold >= 31 ? 8192 : 2048);
    unsigned direction = pin;
    uint8_t axis = 0x95;
    for (unsigned i = 0; i < 2 * (gap + EDGES * interval) + 4096; ++i) {
        if (long_hold && hold > 31 && count && i == last_edge + 9600 + 31 * 32000) {
            if (upper[0x0b] != ((direction ^ idle_reverse) ? 0x7f : 0x80) ||
                !(cpu.mSFR[REG_TCON] & 0x10) || cpu.mLowerData[0x42] != 32 ||
                cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d]) goto fail;
        }
        if (count == EDGES && !restart && i == deadline) {
            if (cpu.mInterruptActive || (cpu.mSFR[REG_TCON] & 0xf8) != (early_restart ? 0x10 : 0) ||
                accepted != accepted_per_burst || qualified != EDGES ||
                t1 != EDGES || !t0 || cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d])
                goto fail;
            if (digital_mode)
                axis = branch && !early_restart ? 0 : ((pin ^ idle_reverse) ? 0x7f : 0x80);
            else axis = (uint8_t)(axis + (pin ? (int)accepted : -(int)accepted));
            if (upper[0x0b] != axis) goto fail;
            restart = 1;
            direction = pin ^ reverse_second;
            next_edge = i + 96;
        }
        if (count < 2 * EDGES && i == next_edge) {
            if (cpu.mSFR[REG_TCON] & 8) goto fail;
            cpu.mSFR[REG_P3] = direction ? 0x10 : 0;
            cpu.mSFR[REG_TCON] |= 8;
            last_edge = i;
            ++count;
            next_edge = i + interval;
            if (count % EDGES == 0) {
                next_edge = 0;
                deadline = i + (early_restart && count == EDGES ? 9600 + 31 * 32000 : gap);
            }
        }
        if (count && i == last_edge + 256)
            cpu.mSFR[REG_P3] = direction ? 0 : 0x10;
        if (independent && count && i == last_edge + (hold ? 9600 + hold * 32000 : 8100)) {
            unsigned in_burst = (count - 1) % EDGES + 1;
            if (upper[0x0b] != 0 || !(cpu.mSFR[REG_TCON] & 0x10) ||
                cpu.mLowerData[0x42] != hold + 1 ||
                (in_burst <= idle_deadzone && cpu.mLowerData[0x6a] != (uint8_t)(direction ? (int)in_burst : -(int)in_burst)) ||
                (in_burst > idle_deadzone && cpu.mLowerData[0x6d] != (direction ? 1 : 255))) goto fail;
        }
        unsigned high = cpu.mInterruptActive & 2;
        unsigned masked = !(cpu.mSFR[REG_IE] & 0x80);
        uint16_t pc = cpu.mPC;
        unsigned executes = cpu.mTickDelay <= 1;
        tick(&cpu);
        if (!high && (cpu.mInterruptActive & 2)) {
            if (masked || !(cpu.mSFR[REG_TCON] & 8)) goto fail;
            ++serviced;
            cpu.mSFR[REG_TCON] &= 0xf7;
        }
        if (executes && cpu.mPC != pc) {
            if (pc == 0x19cf) ++qualified;
            if (pc == (atomic ? 0x1a15 : 0x1a13) ||
                pc == (atomic ? 0x1ab5 : 0x1ab3)) ++accepted;
            if (pc == 0x2c82) ++t0;
            if (pc == 0x35b7) ++t1;
        }
        if (count == 2 * EDGES && i == deadline) {
            if (digital_mode) axis = branch ? 0 : ((direction ^ idle_reverse) ? 0x7f : 0x80);
            else axis = (uint8_t)(axis + (direction ? (int)accepted_per_burst : -(int)accepted_per_burst));
            if (exceptions || cpu.mInterruptActive || (cpu.mSFR[REG_TCON] & 0xf8) ||
                serviced != 2 * EDGES || qualified != 2 * EDGES ||
                accepted != 2 * accepted_per_burst || t1 != 2 * EDGES ||
                !t0 || cpu.mLowerData[0x6a] || cpu.mLowerData[0x6d] ||
                upper[0x0b] != axis || cpu.mSFR[REG_SP] != 0xac ||
                cpu.mSFR[REG_IE] != 0x8e || cpu.mSFR[REG_ACC] != 0x93 ||
                cpu.mSFR[REG_PSW] != 0x80) goto fail;
            return 1;
        }
    }
fail:
    fprintf(stderr, "idle restart failure atomic=%u branch=%u pin=%u interval=%u reverse=%u sent=%u serviced=%u qualified=%u accepted=%u t0=%u t1=%u TCON=%02x count=%u pending=%u direction=%u axis=%u expected_axis=%u exceptions=%u\n",
            atomic, branch, pin, interval, reverse_second, count, serviced, qualified, accepted,
            t0, t1, cpu.mSFR[REG_TCON], cpu.mLowerData[0x42], cpu.mLowerData[0x6a],
            cpu.mLowerData[0x6d], upper[0x0b], axis, exceptions);
    return 0;
}

/* A higher-priority qualified sensor may rearm Timer0 before EA is masked.
   The older pending overflow must not release the just-accepted axis. */
static int stale_rearm(unsigned pin, unsigned site, unsigned branch) {
    uint8_t upper[128] = {0}, xram[256] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = candidate;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.except = fault;
    exceptions = 0;
    for (unsigned i = 0; i < 2000 && cpu.mPC != 0x2375; ++i) tick(&cpu);
    if (cpu.mPC != 0x2375 || cpu.mSFR[REG_SP] != 0xac || exceptions) return 0;
    candidate[0x4000] = 0x80;
    candidate[0x4001] = 0xfe;
    cpu.mPC = 0x4000;
    cpu.mTickDelay = 1;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mSFR[REG_IE] = 0x8e;
    cpu.mSFR[REG_IP] = 4;
    cpu.mSFR[REG_TMOD] = 0x11;
    cpu.mSFR[REG_TCON] = 0x34;
    cpu.mSFR[REG_TH0] = cpu.mSFR[REG_TL0] = 0;
    cpu.mSFR[REG_P3] = pin ? 0x10 : 0;
    cpu.mSFR[0xc0 - 0x80] = branch ? 2 : 0;
    cpu.mLowerData[0x21] |= 1;
    cpu.mLowerData[0x25] &= 0xf7;
    cpu.mLowerData[0x6a] = (uint8_t)(pin ? (int)idle_deadzone : -(int)idle_deadzone);
    cpu.mLowerData[0x6d] = 0;
    upper[6] = digital_mode;
    upper[0x0b] = digital_mode ? 0 : 0x95;
    unsigned injected = 0, high_seen = 0, returned = 0;
    const uint8_t moved = digital_mode ? ((pin ^ idle_reverse) ? 0x7f : 0x80) :
        (0x95 + (pin ? 1 : -1));
    unsigned hold = candidate[0x2cb3];
    unsigned long_hold = candidate[0x2c8b] == 0x30;
    if (long_hold || !digital_mode) hold = 0;  /* Check the first rearmed interval. */
    for (unsigned i = 1; i < 20000 + hold * 32000; ++i) {
        if (!injected && (cpu.mInterruptActive & 1) && cpu.mPC == site && cpu.mTickDelay <= 1) {
            cpu.mSFR[REG_TCON] |= 8;
            injected = i;
        }
        if (injected && i == injected + 256)
            cpu.mSFR[REG_P3] = pin ? 0 : 0x10;
        tick(&cpu);
        if (cpu.mInterruptActive & 2) {
            high_seen = 1;
            cpu.mSFR[REG_TCON] &= 0xf7;
        }
        if (high_seen && !returned && !cpu.mInterruptActive && cpu.mPC == 0x4000) {
            returned = i;
            if (upper[0x0b] != moved || cpu.mLowerData[0x42] != 0 ||
                cpu.mSFR[REG_TH0] < 0xe0 || !(cpu.mSFR[REG_TCON] & 0x10) ||
                cpu.mLowerData[0x6d] != (pin ? 1 : 255)) break;
        }
        if (returned && i == returned + (branch && hold ? 9600 + hold * 32000 : 8100)) {
            if (!exceptions && upper[0x0b] == (digital_mode && branch && !long_hold ? 0 : moved) && cpu.mLowerData[0x42] == (branch ? hold + 1 : 1) &&
                (cpu.mSFR[REG_TCON] & 0x10) && cpu.mLowerData[0x6d] == (pin ? 1 : 255) &&
                cpu.mSFR[REG_SP] == 0xac && cpu.mSFR[REG_IE] == 0x8e &&
                cpu.mSFR[REG_ACC] == 0x93 && cpu.mSFR[REG_PSW] == 0x80) return 1;
            break;
        }
    }
    fprintf(stderr, "stale rearm site=%04x pin=%u branch=%u injected=%u high=%u returned=%u axis=%02x expected=%02x count=%u TH0=%02x TCON=%02x direction=%02x\n",
            site, pin, branch, injected, high_seen, returned, upper[0x0b], moved,
            cpu.mLowerData[0x42], cpu.mSFR[REG_TH0], cpu.mSFR[REG_TCON], cpu.mLowerData[0x6d]);
    return 0;
}

/* The fixed independent-hold ISR deliberately separates release from idle reset.
   Compare each branch to the corresponding OEM transition, adjusting only
   the intentionally retained signed gate state and the elapsed counter. */
static int independent_hold_differential(unsigned all_holds) {
    unsigned original_hold = candidate[0x2cb3];
    unsigned native_hold = stock[0x2cb1];
    unsigned long_hold = candidate[0x2c8b] == 0x30;
    unsigned cases = 0, longest = 0, longest_mask = 0;
    unsigned first = all_holds && original_hold ? (long_hold ? 31 : 1) : original_hold;
    unsigned last = all_holds && original_hold ? (long_hold ? 255 : 30) : original_hold;
    for (unsigned hold = first; hold <= last; ++hold) {
        stock[0x2cb1] = candidate[0x2cb3] = hold;
        for (unsigned branch = 0; branch < 2; ++branch)
            for (unsigned count = 0; count < 256; ++count)
                for (unsigned pin = 0; pin < 2; ++pin)
                    for (unsigned previous = 0; previous < 2; ++previous) {
                        const unsigned ie_values[] = {0x82, 0x86, 0x8e, 0xff};
                        const unsigned sp_values[] = {0xac, 0xd0, 0xfa};
                        for (unsigned e = 0; e < 4; ++e)
                            for (unsigned s = 0; s < 3; ++s) {
                                struct snapshot expected = {0}, actual = {0};
                                unsigned ie = ie_values[e], sp = sp_values[s];
                                unsigned native_branch = branch && (long_hold || count <= hold);
                                if (!execute(stock, native_branch, count, 1, pin, previous, ie, sp, &expected) ||
                                    !execute(candidate, branch, count, 1, pin, previous, ie, sp, &actual)) return 0;
                                expected.sfr[0xc0 - 0x80] = branch ? 2 : 0;
                                if (native_branch && long_hold && count == 31 && count < hold) {
                                    expected.lower[0x6a] = expected.lower[0x6d] = 0;
                                }
                                if (native_branch && !long_hold && count == hold) {
                                    expected.lower[0x42] = hold + 1;
                                    expected.lower[0x6a] = (uint8_t)(0x6a * 17 + 31);
                                    expected.lower[0x6d] = (uint8_t)(0x6d * 17 + 31);
                                }
                                if (memcmp(expected.lower, actual.lower, 128) ||
                                    memcmp(expected.upper, actual.upper, sp - 0x80 + 1) ||
                                    memcmp(expected.sfr, actual.sfr, 128) || actual.stack != 4) {
                                    fprintf(stderr, "independent-hold mismatch hold=%u branch=%u count=%u pin=%u previous=%u IE=%02x SP=%02x\n",
                                            hold, branch, count, pin, previous, ie, sp);
                                    for (unsigned i = 0; i < 128; ++i) {
                                        if (expected.lower[i] != actual.lower[i]) fprintf(stderr, "lower %02x: %02x/%02x\n", i, expected.lower[i], actual.lower[i]);
                                        if (expected.sfr[i] != actual.sfr[i]) fprintf(stderr, "SFR %02x: %02x/%02x\n", i+0x80, expected.sfr[i], actual.sfr[i]);
                                    }
                                    return 0;
                                }
                                if (actual.ticks > longest) longest = actual.ticks;
                                if (actual.mask > longest_mask) longest_mask = actual.mask;
                                ++cases;
                            }
                    }
    }
    stock[0x2cb1] = native_hold;
    candidate[0x2cb3] = original_hold;
    printf("PASS %u fixed independent-hold differential cases; max duration=%u mask=%u model ticks\n",
           cases, longest, longest_mask);
    return 1;
}

static int idle_restart_sweep(void) {
    unsigned cases = 0;
    for (unsigned atomic = 0; atomic < 2; ++atomic)
        for (unsigned branch = 0; branch < 2; ++branch)
            for (unsigned pin = 0; pin < 2; ++pin)
                for (unsigned interval = 8200; interval <= 10000; interval += 1800)
                    for (unsigned reverse = 0; reverse < 2; ++reverse) {
                        if (!idle_restart(atomic ? candidate : stock, atomic, branch, pin, interval, reverse, 0))
                            return 0;
                        ++cases;
                    }
    printf("PASS %u dual autonomous timer idle/restart cases; %u sensor requests\n", cases, cases * 2 * (idle_deadzone + 4));
    if (digital_mode && candidate[0x2c8b] == 0x30 && candidate[0x2cb3] > 31) {
        for (unsigned pin = 0; pin < 2; ++pin)
            for (unsigned interval = 8200; interval <= 10000; interval += 1800)
                for (unsigned reverse = 0; reverse < 2; ++reverse)
                    if (!idle_restart(candidate, 1, 1, pin, interval, reverse, 1)) return 0;
        puts("PASS 8 autonomous restarts after gate reset and before long-hold release");
    }
    return 1;
}

static int load(const char *path, uint8_t *image) {
    FILE *f = fopen(path, "rb");
    if (!f) return 0;
    size_t n = fread(image, 1, 65536, f);
    fclose(f);
    return n == 65536;
}

int main(int argc, char **argv) {
    if ((argc != 4 && argc != 5 && argc != 7) || !load(argv[1], stock) || !load(argv[2], candidate)) return 2;
    digital_mode = atoi(argv[3]);
    if (argc == 7) {
        idle_deadzone = atoi(argv[5]);
        idle_reverse = atoi(argv[6]);
    }
    unsigned all_holds = argc == 4 || (argc == 7 && !strcmp(argv[4], "all-holds"));
    if (digital_mode) {
        if (!independent_hold_differential(all_holds)) return 1;
    }
    for (unsigned branch = 0; branch < 2; ++branch)
        for (unsigned pin = 0; pin < 2; ++pin)
            for (unsigned site = 0x2c82; site <= 0x2c84; site += 2)
                if (!stale_rearm(pin, site, branch)) return 1;
    puts("PASS 8 pre-mask sensor rearm cases");
    if (digital_mode) {
        if ((argc == 4 || all_holds) && idle_deadzone == 12 && !idle_reverse &&
            (!burst_sweep() || !timed_sweep())) return 1;
        return idle_restart_sweep() ? 0 : 1;
    }
    if (argc >= 5) return idle_restart_sweep() ? 0 : 1;
    uint8_t native_hold = stock[0x2cb1], atomic_hold = candidate[0x2cb3];
    unsigned cases = 0;
    for (unsigned threshold = 0; threshold < 256; ++threshold) {
        stock[0x2cb1] = candidate[0x2cb3] = threshold;
        for (unsigned branch = 0; branch < 2; ++branch) {
            unsigned limit = branch ? threshold : 31;
            unsigned counts[] = {0, limit ? limit - 1 : 0, limit, limit < 255 ? limit + 1 : limit};
            for (unsigned c = 0; c < 4; ++c)
                for (unsigned mode = 0; mode < 4; ++mode)
                    for (unsigned pin = 0; pin < 2; ++pin)
                        for (unsigned previous = 0; previous < 2; ++previous) {
                            unsigned ie_values[] = {0x82, 0x86, 0x8e, 0xff};
                            unsigned sp_values[] = {0xac, 0xd0, 0xfa};
                            for (unsigned e = 0; e < 4; ++e)
                                for (unsigned s = 0; s < 3; ++s) {
                                    struct snapshot a = {0}, b = {0};
                                    unsigned sp = sp_values[s], ie = ie_values[e];
                                    if (!execute(stock, branch, counts[c], mode, pin, previous, ie, sp, &a) ||
                                        !execute(candidate, branch, counts[c], mode, pin, previous, ie, sp, &b) ||
                                        memcmp(a.lower, b.lower, 128) ||
                                        memcmp(a.upper, b.upper, sp - 0x80 + 1) ||
                                        memcmp(a.sfr, b.sfr, 128) ||
                                        a.stack != 4 || b.stack != 4 || a.mask) {
                                        fprintf(stderr, "mismatch threshold=%u branch=%u count=%u mode=%u pin=%u previous=%u IE=%02x SP=%02x\n",
                                                threshold, branch, counts[c], mode, pin, previous, ie, sp);
                                        for (unsigned i = 0; i < 128; ++i) {
                                            if (a.lower[i] != b.lower[i]) fprintf(stderr,"lower %02x: %02x/%02x\n",i,a.lower[i],b.lower[i]);
                                            if (a.sfr[i] != b.sfr[i]) fprintf(stderr,"SFR %02x: %02x/%02x\n",i+0x80,a.sfr[i],b.sfr[i]);
                                        }
                                        return 1;
                                    }
                                    if (b.mask > max_mask) max_mask = b.mask;
                                    if (b.stack > max_stack) max_stack = b.stack;
                                    if (a.ticks > max_native) max_native = a.ticks;
                                    if (b.ticks > max_atomic) max_atomic = b.ticks;
                                    ++cases;
                                }
                        }
        }
    }
    printf("PASS %u differential Timer0 cases; max mask=%u model ticks; IRQ stack=%u bytes; max stock/atomic duration=%u/%u model ticks\n",
           cases, max_mask, max_stack, max_native, max_atomic);
    if (!burst_sweep() || !timed_sweep()) return 1;
    stock[0x2cb1] = native_hold;
    candidate[0x2cb3] = atomic_hold;
    return idle_restart_sweep() ? 0 : 1;
}
"""


class AtomicTimerDifferential(unittest.TestCase):
    def test_oem_equivalence_and_model_budget(self):
        gcc = shutil.which("gcc")
        emulator = Path(__file__).resolve().parents[2] / "work/emu8051"
        if not gcc or not emulator.is_dir():
            self.skipTest("GCC and OEM emulator source required")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixture = root / "timer.c"
            fixture.write_text(FIXTURE, encoding="ascii")
            runner = root / "timer.exe"
            subprocess.run([gcc, "-O2", "-I" + str(emulator), str(fixture),
                            *(str(emulator / name) for name in ("core.c", "opcodes.c", "disasm.c")),
                            "-o", str(runner)], check=True, capture_output=True)
            for mode in ("analog", "digital"):
                images = []
                for angular in (False, True):
                    output = root / ("angular_offline.hex" if angular else "native_offline.hex")
                    build(output, mode=mode, deadzone_pulses=12 if angular else 0)
                    image = bytearray([255]) * 65536
                    for address, value in parse_hex(output).items():
                        image[address] = value
                    binary = output.with_suffix(".bin")
                    binary.write_bytes(image)
                    images.append(str(binary))
                result = subprocess.run([str(runner), *images, str(int(mode == "digital"))], capture_output=True, text=True, timeout=180)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                print(mode, result.stdout.strip())
            for hold, deadzone, reverse in ((0, 12, False), (2, 12, False), (30, 12, False),
                                             (1, 1, True), (10, 50, True),
                                             (31, 12, False), (32, 1, True), (255, 50, True),
                                             (0, 1, False), (0, 1, True), (0, 12, True),
                                             (0, 50, False), (0, 50, True)):
                images = []
                for angular in (False, True):
                    output = root / ("angular_offline.hex" if angular else "native_offline.hex")
                    build(output, mode="digital", deadzone_pulses=deadzone if angular else 0,
                          hold_ticks=hold, reverse=reverse)
                    image = bytearray([255]) * 65536
                    for address, value in parse_hex(output).items():
                        image[address] = value
                    binary = output.with_suffix(".bin")
                    binary.write_bytes(image)
                    images.append(str(binary))
                result = subprocess.run([str(runner), *images, "1", "all-holds" if hold == 31 else "idle-only", str(deadzone), str(int(reverse))],
                                        capture_output=True, text=True, timeout=180)
                self.assertEqual(result.returncode, 0, f"hold={hold} deadzone={deadzone} reverse={reverse}: " + result.stdout + result.stderr)
                print(f"digital hold={hold} deadzone={deadzone} reverse={reverse}", result.stdout.strip())


if __name__ == "__main__":
    unittest.main()
