#ifndef SS001_RESTART_TT_JOURNAL_H
#define SS001_RESTART_TT_JOURNAL_H

#include "tt_codec.h"

/* Return 0/1 for a valid selected slot, or 2 if neither slot is valid.
 * EEPROM offsets, transport, and device write operations remain external.
 */
uint8_t tt_journal_recover(const uint8_t TT_BUFFER *first,
                           const uint8_t TT_BUFFER *second,
                           tt_settings TT_BUFFER *settings,
                           uint8_t TT_BUFFER *sequence);

/* Prepare the next full record without touching either source slot.
 * Returns target slot 0/1, or 2 for an invalid new setting/buffer.
 * The EEPROM driver must write, read back, and verify before ACK.
 */
uint8_t tt_journal_stage(const uint8_t TT_BUFFER *first,
                         const uint8_t TT_BUFFER *second,
                         const tt_settings TT_BUFFER *new_settings,
                         uint8_t TT_BUFFER *record);

#endif
