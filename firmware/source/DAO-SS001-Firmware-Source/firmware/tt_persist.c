#include "tt_persist.h"

#if defined(__SDCC_mcs51) && defined(SS001_TT_IDATA_BUFFER)
/* This profile requires serialized load and save. Reuse the slot
 * buffers in this profile to avoid a second pair of static SDCC locals. */
static __data uint8_t first[TT_RECORD_SIZE], second[TT_RECORD_SIZE];

static uint8_t read_slots(void) {
#else
static uint8_t read_slots(uint8_t TT_BUFFER *first, uint8_t TT_BUFFER *second) {
#endif
    if (!tt_slot_read(0, first)) return 0;
    return tt_slot_read(1, second);
}

uint8_t tt_persist_load(tt_settings TT_BUFFER *settings) {
    uint8_t TT_BUFFER sequence;
#if !defined(__SDCC_mcs51) || !defined(SS001_TT_IDATA_BUFFER)
    uint8_t TT_BUFFER first[TT_RECORD_SIZE], second[TT_RECORD_SIZE];
#endif
    const uint8_t TT_BUFFER *erased = first;
#ifdef SS001_TT_PAGED_BUFFER
    const uint8_t TT_BUFFER *other = second;
#endif
    uint8_t index;
#if defined(__SDCC_mcs51) && defined(SS001_TT_IDATA_BUFFER)
    if (!settings || !read_slots()) return 0;
#else
    if (!settings || !read_slots(first, second)) return 0;
#endif
    if (tt_journal_recover(first, second, settings, &sequence) != 2) return 1;
    /* The first write stages version 1, sequence 0 in slot 0. The
     * platform's zero marker identifies an uncommitted slot. */
    if (first[0] == 0) {
        if ((first[1] != 1 && first[1] != 0xff) ||
            (first[2] != 0 && first[2] != 0xff)) return 0;
        erased = second;
    }
#ifdef SS001_TT_PAGED_BUFFER
    /* Pointer walks allow the compiler to reuse the paged registers. */
    index = TT_RECORD_SIZE;
    do {
        if ((*erased++ & *other++) != 0xff) return 0;
    } while (--index);
#else
    for (index = TT_RECORD_SIZE; index-- > 0;)
        if ((erased[index] & second[index]) != 0xff) return 0;
#endif
    settings->sensitivity = 10;
    settings->deadzone = 0;
    settings->hold_ms = 0;
    settings->digital = 0;
    return 1;
}

uint8_t tt_persist_save(const tt_settings TT_BUFFER *settings) {
    uint8_t TT_BUFFER record[TT_RECORD_SIZE];
#if !defined(__SDCC_mcs51) || !defined(SS001_TT_IDATA_BUFFER)
    uint8_t TT_BUFFER first[TT_RECORD_SIZE], second[TT_RECORD_SIZE];
#endif
    uint8_t slot, index;
#ifdef SS001_TT_PAGED_BUFFER
    const uint8_t TT_BUFFER *actual = first;
    const uint8_t TT_BUFFER *expected = record;
#endif
#if defined(__SDCC_mcs51) && defined(SS001_TT_IDATA_BUFFER)
    if (!settings || !read_slots()) return 0;
#else
    if (!settings || !read_slots(first, second)) return 0;
#endif
    /* REV9650 uses 16-byte records beginning with 0xA5. Preserve them
     * until a compatible migration and physical slot map are available. */
    if (first[0] == 0xA5 || second[0] == 0xA5) return 0;
    slot = tt_journal_stage(first, second, settings, record);
    if (slot > 1 || !tt_slot_write(slot, record)) return 0;
    if (!tt_slot_read(slot, first)) return 0;
#ifdef SS001_TT_PAGED_BUFFER
    index = TT_RECORD_SIZE;
    do {
        if (*actual++ ^ *expected++) return 0;
    } while (--index);
#else
    for (index = TT_RECORD_SIZE; index-- > 0;)
        if (first[index] ^ record[index]) return 0;
#endif
    return 1;
}
