/* Execute stock and fixed-profile sensor paths on the 8051 emulator. */
#include <stdint.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "emu8051.h"

static uint8_t stock[65536], candidate[65536];

struct result {
    uint8_t axis, counter, mode;
    uint8_t registers[5];
    uint8_t fifo[49], fifo_count, send_length;
};

struct irq_input {
    uint8_t pins, mode, counter, gates, prior_direction;
};

struct irq_result {
    uint8_t axis, accepted;
    uint8_t flags[5], counters[4];
};

static int run_sensor_irq(uint8_t *rom, const struct irq_input *input,
                          struct irq_result *result) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    const uint16_t return_pc = 0x3000;
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.mSFR[REG_P3] = input->pins;
    cpu.mSFR[REG_ACC] = 0x93;
    cpu.mSFR[REG_B] = 0xa6;
    cpu.mSFR[REG_PSW] = 0x80;
    cpu.mLowerData[0x21] = input->gates & 1;        /* bit 0x08 */
    cpu.mLowerData[0x25] = (input->gates & 2) << 2; /* bit 0x2B */
    cpu.mLowerData[0x26] = input->prior_direction;  /* bit 0x30 */
    cpu.mLowerData[0x6a] = cpu.mLowerData[0x6d] = input->counter;
    upper[0x86 - 0x80] = input->mode;
    upper[0x8b - 0x80] = 0x95;
    cpu.mSFR[REG_SP] = 0x50;
    push_to_stack(&cpu, return_pc & 0xff);
    push_to_stack(&cpu, return_pc >> 8);
    cpu.mInterruptActive = 1;
    cpu.mPC = 0x19a8;
    result->accepted = 0;
    for (unsigned ticks = 0; ticks < 500 && cpu.mPC != return_pc; ++ticks) {
        if (cpu.mPC == 0x1a13 || cpu.mPC == 0x1ab3) result->accepted = 1;
        tick(&cpu);
    }
    if (cpu.mPC != return_pc || cpu.mInterruptActive ||
        cpu.mSFR[REG_SP] != 0x50 || cpu.mSFR[REG_ACC] != 0x93 ||
        cpu.mSFR[REG_B] != 0xa6 || cpu.mSFR[REG_PSW] != 0x80 ||
        upper[0x86 - 0x80] != input->mode)
        return 0;
    result->axis = upper[0x8b - 0x80];
    memcpy(result->flags, &cpu.mLowerData[0x21], sizeof result->flags);
    result->counters[0] = cpu.mLowerData[0x6a];
    result->counters[1] = cpu.mLowerData[0x6d];
    result->counters[2] = cpu.mLowerData[0x6e];
    result->counters[3] = cpu.mLowerData[0x6f];
    return 1;
}

static int check_sensor_irq(unsigned gain, unsigned reverse, unsigned digital, unsigned fixed_analog) {
    const uint8_t modes[] = {0, 1, 2, 3, 255};
    const uint8_t counters[] = {0, 1, 2, 3, 254, 255};
    unsigned accepted = 0, blocked = 0;
    for (unsigned pins = 0; pins < 4; ++pins)
        for (unsigned mode = 0; mode < sizeof modes; ++mode)
            for (unsigned counter = 0; counter < sizeof counters; ++counter)
                for (unsigned gates = 0; gates < 4; ++gates)
                    for (unsigned prior = 0; prior < 2; ++prior) {
                        struct irq_input input = {pins << 3, modes[mode], counters[counter], gates, prior};
                        struct irq_result original, actual;
                        if (!run_sensor_irq(stock, &input, &original) ||
                            !run_sensor_irq(candidate, &input, &actual)) return 0;
                        uint8_t expected = original.axis;
                        if (original.accepted) {
                            ++accepted;
                            int step = pins & 2 ? 1 : -1;
                            if (digital)
                                expected = ((pins & 2) != 0) ^ reverse ? 0x7f : 0x80;
                            else if (fixed_analog || input.mode == 0)
                                expected = (uint8_t)(0x95 + step * (reverse ? -(int)gain : (int)gain));
                            else if (input.mode == 2)
                                expected = (uint8_t)(0x95 - step * (int)gain);
                        } else {
                            ++blocked;
                        }
                        if (actual.accepted != original.accepted || actual.axis != expected ||
                            memcmp(actual.flags, original.flags, sizeof actual.flags) != 0 ||
                            memcmp(actual.counters, original.counters, sizeof actual.counters) != 0) {
                            fprintf(stderr, "IRQ mismatch pins=%u mode=%u counter=%u gates=%u prior=%u\n",
                                    pins, input.mode, input.counter, gates, prior);
                            return 0;
                        }
                    }
    printf("PASS sensor IRQ: %u accepted, %u blocked\n", accepted, blocked);
    return accepted > 0 && blocked > 0;
}

static int capture_report(struct em8051 *cpu, unsigned mode, struct result *result) {
    cpu->mUpperData[0x86 - 0x80] = mode;
    cpu->mUpperData[0x92 - 0x80] = 0x5a;
    cpu->mUpperData[0x93 - 0x80] = 0xc3;
    cpu->mPC = 0x325c;
    for (unsigned ticks = 0; ticks < 500 && cpu->mPC != 0x3273; ++ticks) {
        if (cpu->mCodeMem[cpu->mPC] == 0xf0 &&
            cpu->mSFR[REG_DPH] == 0xff && cpu->mSFR[REG_DPL] == 0xdc) {
            if (result->fifo_count >= sizeof result->fifo) return 0;
            result->fifo[result->fifo_count++] = cpu->mSFR[REG_ACC];
        }
        tick(cpu);
    }
    result->send_length = cpu->mSFR[0xfa - 0x80];
    return cpu->mPC == 0x3273;
}

static int run(uint8_t *rom, unsigned start, unsigned end, unsigned mode,
               unsigned axis, unsigned reload, unsigned counter, unsigned wire_mode,
               struct result *result) {
    uint8_t xram[256] = {0}, upper[128] = {0};
    struct em8051 cpu = {0};
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = xram;
    cpu.mExtDataMaxIdx = 255;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.mSFR[REG_PSW] = 0x10 | ((reload & 1) << 7); /* Bank 2; exercise both carry states. */
    cpu.mLowerData[0x10] = counter;
    cpu.mLowerData[0x17] = reload;
    cpu.mLowerData[counter] = 3;
    cpu.mUpperData[0x86 - 0x80] = mode;
    cpu.mUpperData[0x8b - 0x80] = axis;
    cpu.mPC = start;
    for (unsigned tick_count = 0; tick_count < 100 && cpu.mPC != end; ++tick_count)
        tick(&cpu);
    if (cpu.mPC != end) return 0;
    result->axis = cpu.mUpperData[0x8b - 0x80];
    result->counter = cpu.mLowerData[counter];
    result->mode = cpu.mUpperData[0x86 - 0x80];
    result->registers[0] = cpu.mSFR[REG_ACC];
    result->registers[1] = cpu.mSFR[REG_PSW];
    result->registers[2] = cpu.mSFR[REG_SP];
    result->registers[3] = cpu.mLowerData[0x10]; /* R0 */
    result->registers[4] = cpu.mLowerData[0x17]; /* R7 */
    result->fifo_count = 0;
    if (wire_mode < 3 && axis == 127 && reload == 2)
        return capture_report(&cpu, wire_mode, result);
    return 1;
}

int main(int argc, char **argv) {
    FILE *file;
    if (argc != 6) return 2;
    file = fopen(argv[1], "rb");
    if (!file || fread(stock, 1, sizeof stock, file) != sizeof stock) return 2;
    fclose(file);
    file = fopen(argv[2], "rb");
    if (!file || fread(candidate, 1, sizeof candidate, file) != sizeof candidate) return 2;
    fclose(file);
    unsigned gain = (unsigned)atoi(argv[3]);
    unsigned reverse = (unsigned)atoi(argv[4]);
    unsigned digital = (unsigned)atoi(argv[5]);
    unsigned fixed_analog = !digital && candidate[0x1a15] == 0x74 && candidate[0x1a16] == 0;
    if (!check_sensor_irq(gain, reverse, digital, fixed_analog)) return 5;
    const unsigned starts[] = {0x1a13, 0x1ab3};
    /* Shared-pointer layouts reload R0, and arithmetic layouts reload A
       before the first branch of the OEM continuation. */
    const unsigned ends[] = {gain > 4 ? 0x1a34 : gain > 2 ? 0x1a33 : 0x1a31,
                             gain > 4 ? 0x1ad4 : gain > 2 ? 0x1ad3 : 0x1ad1};
    const unsigned counters[] = {0x6d, 0x6a};
    const unsigned reloads[] = {0, 1, 2, 255};
    for (unsigned path = 0; path < 2; ++path)
        for (unsigned mode = 0; mode < 256; ++mode)
            for (unsigned axis = 0; axis < 256; ++axis)
                for (unsigned k = 0; k < 4; ++k) {
                    struct result original, actual;
                    if (!run(stock, starts[path], ends[path], digital ? 1 : fixed_analog ? 0 : mode, axis, reloads[k],
                             counters[path], mode, &original) ||
                        !run(candidate, starts[path], ends[path], mode, axis, reloads[k],
                             counters[path], mode, &actual)) return 3;
                    uint8_t expected = original.axis;
                    if (!digital && (fixed_analog || mode == 0))
                        expected = (uint8_t)(axis + ((path ^ !reverse) ? gain : -gain));
                    else if (!digital && mode == 2)
                        expected = (uint8_t)(axis + (path ? gain : -gain));
                    else if (digital && reverse)
                        expected = (uint8_t)(0xff - original.axis);
                    if (gain > 4 && (fixed_analog || mode == 0 || mode == 2)) {
                        /* ADD changes C, AC and OV, none consumed before the
                           OEM ISR restores PSW (checked by run_sensor_irq). */
                        original.registers[1] &= 0x3b;
                        actual.registers[1] &= 0x3b;
                    }
                    if (actual.axis != expected || actual.counter != original.counter ||
                        actual.mode != mode || memcmp(original.registers, actual.registers,
                                                     sizeof actual.registers) != 0) {
                        fprintf(stderr, "mismatch path=%u mode=%u axis=%u reload=%u\n",
                                path, mode, axis, reloads[k]);
                        return 1;
                    }
                    if (mode < 3 && axis == 127 && reloads[k] == 2) {
                        unsigned length = mode == 2 ? 49 : 5;
                        if (mode != 2) original.fifo[0] = expected;
                        if (actual.fifo_count != length || original.fifo_count != length ||
                            actual.send_length != length || original.send_length != length ||
                            memcmp(original.fifo, actual.fifo, length) != 0) {
                            fprintf(stderr, "FIFO mismatch path=%u mode=%u\n", path, mode);
                            return 4;
                        }
                    }
                }
    puts("PASS 524288 sensor-path cases");
    return 0;
}
