#include "tt_settings.h"

/* ROM-fitting offline runtime uses only validity checking from the larger
 * settings codec. The wire format is handled by tt_hid_payload.c instead. */
#if !defined(SS001_TT_COMPACT_HISTORY) || !defined(SS001_PC_NO_INPUT_DELAY_PROBE)
#error This small validation-only module requires the no-input-delay profile
#endif

uint8_t ss001_tt_settings_valid(const ss001_tt_settings SS001_TT_SETTINGS_SOURCE *settings) SS001_TT_CODEC_CALL {
    return settings && !(settings->flags & 0xFC) &&
           settings->deadzone_counts <= 50 && settings->gain_milli <= 2000;
}
