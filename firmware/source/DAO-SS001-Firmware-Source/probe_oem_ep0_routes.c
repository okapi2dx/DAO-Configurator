/* Read-only synthetic SETUP probe of the stock USB EP0 handler.
 * Stock code bytes are loaded into the emulator. No HEX patch or USB access.
 */
#define main stock_control_original_main
#include "../work/simulate_stock_control.c"
#undef main

static void probe(unsigned mode, unsigned get, unsigned report_type, unsigned interface,
                  unsigned id, unsigned length) {
    struct em8051 c;
    int completed;
    memset(&c, 0, sizeof(c));
    memset(ram, 0, sizeof(ram));
    memset(upper, 0, sizeof(upper));
    memset(setup, 0, sizeof(setup));
    readn = sentn = faults = fifo_underflows = 0;
    readlimit = 8;
    c.mCodeMem = rom;
    c.mCodeMemMaxIdx = 65535;
    c.mExtData = ram;
    c.mExtDataMaxIdx = 65535;
    c.mUpperData = upper;
    reset(&c, false);
    c.except = fault;
    c.xread = rd;
    c.xwrite = wr;
    c.mSFR[REG_SP] = 0xac;
    if (mode) c.mLowerData[0x26] |= 4;
    setup[0] = get ? 0xa1 : 0x21;
    setup[1] = get ? 1 : 9;
    setup[2] = (uint8_t)id;
    setup[3] = (uint8_t)report_type;
    setup[4] = (uint8_t)interface;
    setup[6] = (uint8_t)length;
    completed = call(&c, 0x1f83);
    printf("%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u,%u\n",
           mode, get, report_type, interface, id, length, completed,
           readn, sentn, (c.mLowerData[0x26] >> 1) & 1u,
           c.mSFR[0xe1 - 0x80] & 3u, c.mSFR[0xf1 - 0x80] & 3u,
           c.mSFR[0xf9 - 0x80], faults);
}

int main(int argc, char **argv) {
    static const unsigned ids[] = {0, 1, 0xef, 0xf4, 0xf5, 0xf8};
    static const unsigned lengths[] = {0, 1, 7, 8, 9, 64};
    FILE *file;
    unsigned mode, get, report_type, interface, i, j;
    if (argc != 2 || !(file = fopen(argv[1], "rb"))) return 2;
    if (fread(rom, 1, sizeof(rom), file) != sizeof(rom)) {
        fclose(file);
        return 2;
    }
    fclose(file);
    puts("mode,get,report_type,interface,id,length,completed,setup_reads,sent,"
         "set_pending,e1_low,f1_low,f9,faults");
    for (mode = 0; mode < 2; ++mode)
        for (get = 0; get < 2; ++get)
            for (report_type = 1; report_type <= 3; ++report_type)
                for (interface = 0; interface < 3; ++interface)
                    for (i = 0; i < sizeof(ids)/sizeof(ids[0]); ++i)
                        for (j = 0; j < sizeof(lengths)/sizeof(lengths[0]); ++j)
                            probe(mode, get, report_type, interface, ids[i], lengths[j]);
    return 0;
}

