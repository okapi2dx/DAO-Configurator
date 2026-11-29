#include "tt_journal.h"

uint8_t tt_journal_recover(const uint8_t TT_BUFFER *first,
                           const uint8_t TT_BUFFER *second,
                           tt_settings TT_BUFFER *settings,
                           uint8_t TT_BUFFER *sequence) {
    uint8_t second_newer;
    if (!first || !second) return 2;

    /* Byte 2 holds the sequence. Try the newer slot first, but only a
     * fully validated record may supply settings. A tie favors slot 0. */
    second_newer = (uint8_t)(second[2] - first[2] - 1) < 127;
    if (second_newer) {
        const uint8_t TT_BUFFER *swap = first;
        first = second;
        second = swap;
    }
    if (tt_decode(first, settings, sequence)) return second_newer;
    if (tt_decode(second, settings, sequence)) return second_newer ^ 1;
    return 2;
}

uint8_t tt_journal_stage(const uint8_t TT_BUFFER *first,
                         const uint8_t TT_BUFFER *second,
                         const tt_settings TT_BUFFER *new_settings,
                         uint8_t TT_BUFFER *record) {
    tt_settings TT_BUFFER previous;
    uint8_t TT_BUFFER previous_sequence;
    uint8_t active;
    if (!first || !second) return 2;
    /* Keep record separate from both input slots. */
    active = tt_journal_recover(first, second, &previous, &previous_sequence);
    /* Active slot 0 advances to 1; slot 1 or empty journal advances to 0. */
    if (!tt_encode(new_settings, active == 2 ? 0 : (uint8_t)(previous_sequence + 1), record))
        return 2;
    return active == 0;
}
