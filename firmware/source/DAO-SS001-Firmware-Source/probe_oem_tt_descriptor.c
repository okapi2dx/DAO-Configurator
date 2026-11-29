/* Run the patched normal-mode GET_DESCRIPTOR route in the 8051 emulator. */
#define main stock_control_main
#include "../work/simulate_stock_control.c"
#undef main

int main(int argc, char **argv) {
    static const unsigned lengths[] = {0, 1, 8, 49, 50, 63, 64, 65, 66, 67, 255, 256};
    FILE *file;
    unsigned i, descriptor_address;
    if (argc != 2 || !(file = fopen(argv[1], "rb"))) return 2;
    if (fread(rom, 1, sizeof rom, file) != sizeof rom) {
        fclose(file);
        return 2;
    }
    fclose(file);
    descriptor_address = (rom[0x197F] << 8) | rom[0x1982];

    if (rom[0x046B] != 66 || rom[0x046C] != 0 ||
        descriptor_address < 0x3798 || descriptor_address + 66 > 0x3F40 ||
        !check(0x80, 1, 0, 18, 0x0427, 18) ||
        !check(0x80, 2, 0, 255, 0x0439, 91) ||
        !check(0x81, 0x22, 0, 255, 0x0540, 47) ||
        !check(0x81, 0x22, 2, 255, 0x0501, 63))
        return 1;

    for (i = 0; i < sizeof lengths / sizeof lengths[0]; ++i) {
        unsigned requested = lengths[i];
        unsigned total = requested < 66 ? requested : 66;
        if (!check(0x81, 0x22, 1, (uint16_t)requested, descriptor_address, total))
            return 1;
    }
    return 0;
}
