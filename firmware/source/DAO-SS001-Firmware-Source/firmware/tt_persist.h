#ifndef SS001_RESTART_TT_PERSIST_H
#define SS001_RESTART_TT_PERSIST_H

#include "tt_journal.h"

/* Platform adapter. Slot addresses and I2C implementation must be approved
 * before these functions are wired to a real AT24C128.
 * Each read/write transfers exactly TT_RECORD_SIZE bytes.
 * Writes must set byte 0 to zero first, write bytes 1..7 in order, then
 * commit the record marker. Return 1 only after all operations succeeded.
 */
uint8_t tt_slot_read(uint8_t slot, uint8_t TT_BUFFER *record);
uint8_t tt_slot_write(uint8_t slot, const uint8_t TT_BUFFER *record);

/* Return 1 for a valid record or an empty/interrupted first save, supplying
 * defaults in the latter case. Return 0 for unknown data or a read fault. */
uint8_t tt_persist_load(tt_settings TT_BUFFER *settings);

/* Return 1 only after inactive-slot write and exact readback verification. */
uint8_t tt_persist_save(const tt_settings TT_BUFFER *settings);

#endif
