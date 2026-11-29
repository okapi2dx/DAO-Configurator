#include "tt_persist.h"

/* Emulator-only backing store. The fixture initializes these bytes to 0xff. */
static __idata uint8_t slots[2][TT_RECORD_SIZE];

uint8_t tt_slot_read(uint8_t slot, uint8_t TT_BUFFER *out) {
    uint8_t count;
    uint8_t __idata *source = slots[slot];
    for (count = TT_RECORD_SIZE; count; --count) *out++ = *source++;
    return 1;
}

uint8_t tt_slot_write(uint8_t slot, const uint8_t TT_BUFFER *in) {
    uint8_t count, marker = *in++;
    uint8_t __idata *dest = slots[slot];
    *dest = 0;
    for (count = TT_RECORD_SIZE - 1; count; --count) *++dest = *in++;
    slots[slot][0] = marker;
    return 1;
}
