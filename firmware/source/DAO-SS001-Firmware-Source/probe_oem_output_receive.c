/* Synthetic EP0 Output SET data-stage probe. OEM bytes stay untouched. */
#define main stock_control_original_main
#include "../work/simulate_stock_control.c"
#undef main

static int probe(unsigned mode, unsigned length, unsigned available) {
    struct em8051 cpu;
    unsigned i;
    uint8_t lower_before[128], upper_before[128], xram_before[65536];
    unsigned lower_changes = 0, upper_changes = 0, xram_changes = 0;
    char lower_sites[512] = "", upper_sites[512] = "";
    size_t lower_used = 0, upper_used = 0;
    memset(&cpu, 0, sizeof(cpu));
    memset(ram, 0, sizeof(ram));
    memset(upper, 0, sizeof(upper));
    readn = sentn = faults = fifo_underflows = 0;
    readlimit = 8;
    cpu.mCodeMem = rom;
    cpu.mCodeMemMaxIdx = 65535;
    cpu.mExtData = ram;
    cpu.mExtDataMaxIdx = 65535;
    cpu.mUpperData = upper;
    reset(&cpu, false);
    cpu.except = fault;
    cpu.xread = rd;
    cpu.xwrite = wr;
    cpu.mSFR[REG_SP] = 0xac;
    if (mode) cpu.mLowerData[0x26] |= 4;
    memset(setup, 0, sizeof(setup));
    setup[0] = 0x21;
    setup[1] = 9;
    setup[2] = 1;
    setup[3] = 2;
    setup[4] = 1;
    setup[6] = (uint8_t)length;
    if (!call(&cpu, 0x1f83)) return 0;
    if (!(cpu.mLowerData[0x26] & 2)) return 0;
    memcpy(lower_before, cpu.mLowerData, sizeof(lower_before));
    memcpy(upper_before, upper, sizeof(upper_before));
    memcpy(xram_before, ram, sizeof(xram_before));
    readn = sentn = faults = fifo_underflows = 0;
    readlimit = available;
    for (i = 0; i < readlimit; ++i) setup[i] = (uint8_t)(0xa0 + i);
    cpu.mSFR[0xd4 - 0x80] = 5;
    {
        int completed = call(&cpu, 0x0043);
        if (available < (mode ? 20u : 10u)) {
            if (completed || readn != available || faults != 1 || fifo_underflows != 1)
                return 0;
        } else if (!completed || readn != (mode ? 20u : 10u) || faults || fifo_underflows) {
            return 0;
        }
    }
    for (i = 0; i < sizeof(lower_before); ++i)
        if (lower_before[i] != cpu.mLowerData[i]) {
            lower_changes++;
            lower_used += (size_t)snprintf(lower_sites + lower_used,
                sizeof(lower_sites) - lower_used, "%s%02X", lower_used ? ";" : "", i);
        }
    for (i = 0; i < sizeof(upper_before); ++i)
        if (upper_before[i] != upper[i]) {
            upper_changes++;
            upper_used += (size_t)snprintf(upper_sites + upper_used,
                sizeof(upper_sites) - upper_used, "%s%02X", upper_used ? ";" : "", i + 128);
        }
    for (i = 0; i < sizeof(xram_before); ++i)
        if (xram_before[i] != ram[i]) xram_changes++;
    printf("%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%s,%s\n", mode, length, available, readn,
           (cpu.mLowerData[0x26] >> 1) & 1u, faults, fifo_underflows,
           lower_changes, upper_changes, xram_changes, lower_sites, upper_sites);
    return 1;
}

int main(int argc, char **argv) {
    FILE *f;
    unsigned mode, i;
    static const unsigned lengths[] = {0, 1, 7, 8, 9, 10, 18, 64};
    if (argc != 2 || !(f = fopen(argv[1], "rb"))) return 2;
    if (fread(rom, 1, sizeof(rom), f) != sizeof(rom)) {
        fclose(f);
        return 2;
    }
    fclose(f);
    puts("mode,setup_length,available,fifo_reads,pending_after,faults,underflows,lower_changes,upper_changes,xram_changes,lower_sites,upper_sites");
    for (mode = 0; mode < 2; ++mode)
        for (i = 0; i < sizeof(lengths) / sizeof(lengths[0]); ++i)
            if (!probe(mode, lengths[i], mode ? 20 : 10) ||
                !probe(mode, lengths[i], 8)) return 1;
    return 0;
}
