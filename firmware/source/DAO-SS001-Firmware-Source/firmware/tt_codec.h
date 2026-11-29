#ifndef SS001_RESTART_TT_CODEC_H
#define SS001_RESTART_TT_CODEC_H

#include <stdint.h>

/* Offline firmware component. HID/EEPROM mapping and OEM calling ABI pending. */
#define TT_RECORD_SIZE 8
/* Set for all translation units when building the compact IDATA profile. */
#if defined(__SDCC_mcs51) && defined(SS001_TT_IDATA_BUFFER)
#define TT_BUFFER __idata
#elif defined(__SDCC_mcs51)
#define TT_BUFFER __xdata
#else
#define TT_BUFFER
#endif

typedef struct {
    uint8_t sensitivity;
    uint8_t deadzone;
    uint8_t hold_ms;
    uint8_t digital; /* bit 0: digital, bit 1: reverse */
} tt_settings;

uint8_t tt_encode(const tt_settings TT_BUFFER *settings, uint8_t sequence, uint8_t TT_BUFFER *out);
uint8_t tt_decode(const uint8_t TT_BUFFER *data, tt_settings TT_BUFFER *settings, uint8_t TT_BUFFER *sequence);

#endif
