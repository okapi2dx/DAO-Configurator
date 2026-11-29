#include "tt_codec.h"

#include <stddef.h>

/* The on-EEPROM settings bytes follow this structure's byte layout. */
typedef char tt_record_settings_layout[
    sizeof(tt_settings) == 4 &&
    offsetof(tt_settings, sensitivity) == 0 &&
    offsetof(tt_settings, deadzone) == 1 &&
    offsetof(tt_settings, hold_ms) == 2 &&
    offsetof(tt_settings, digital) == 3 ? 1 : -1
];

#ifdef SS001_TT_PAGED_CRC
#if !defined(__SDCC_mcs51) || !defined(SS001_TT_PAGED_BUFFER)
#error Paged validation requires MCS-51 paged buffers
#endif
/* Callers validate non-null pointers before entering this local helper. */
static uint8_t tt_valid(const uint8_t TT_BUFFER *settings) __naked {
    (void)settings;
    __asm
        mov r0,dpl
        movx a,@r0
        dec a
        clr c
        subb a,#10
        jnc 00001$
        inc r0
        movx a,@r0
        clr c
        subb a,#51
        jnc 00001$
        inc r0
        inc r0
        movx a,@r0
        clr c
        subb a,#4
        jnc 00001$
        mov dpl,#1
        ret
00001$:
        mov dpl,#0
        ret
    __endasm;
}
#else
static uint8_t tt_valid(const uint8_t TT_BUFFER *settings) {
    return (uint8_t)(settings[0] - 1) < 10 && settings[1] <= 50 && settings[3] <= 3;
}
#endif

#ifdef SS001_TT_PAGED_CRC
#if !defined(__SDCC_mcs51) || !defined(SS001_TT_PAGED_BUFFER)
#error Paged CRC requires MCS-51 paged buffers
#endif
/* The paged pointer is passed in DPL. Preserve working registers because
 * SDCC retains live values across these local naked helper calls. */
static uint8_t tt_crc8(const uint8_t TT_BUFFER *data) __naked {
    (void)data;
    __asm
        push ar0
        push ar5
        push ar6
        push ar7
        mov r0,dpl
        mov r6,#7
        mov r7,#0
00001$:
        movx a,@r0
        xrl a,r7
        inc r0
        mov r5,#8
00002$:
        add a,acc
        jnc 00003$
        xrl a,#7
00003$:
        djnz r5,00002$
        mov r7,a
        djnz r6,00001$
        mov dpl,r7
        pop ar7
        pop ar6
        pop ar5
        pop ar0
        ret
    __endasm;
}
#else
static uint8_t tt_crc8(const uint8_t TT_BUFFER *data) {
    uint8_t crc = 0;
    uint8_t i;
    uint8_t bit;
    for (i = 0; i < 7; ++i) {
        crc ^= data[i];
        for (bit = 0; bit < 8; ++bit) {
            uint8_t upper = crc & 0x80;
            crc <<= 1;
            if (upper) crc ^= 0x07;
        }
    }
    return crc;
}
#endif

#ifdef SS001_TT_PAGED_CRC
/* The second paged pointer is passed in SDCC's static parameter byte. */
static void copy_settings(const uint8_t TT_BUFFER *source, uint8_t TT_BUFFER *destination) __naked {
    (void)source;
    (void)destination;
    __asm
        push ar1
        push ar7
        mov r1,dpl
        mov r0,_copy_settings_PARM_2
        mov r7,#4
00001$:
        movx a,@r1
        movx @r0,a
        inc r1
        inc r0
        djnz r7,00001$
        pop ar7
        pop ar1
        ret
    __endasm;
}
#else
static void copy_settings(const uint8_t TT_BUFFER *source, uint8_t TT_BUFFER *destination) {
    uint8_t count = sizeof(tt_settings);
    do {
        *destination++ = *source++;
    } while (--count);
}
#endif

uint8_t tt_encode(const tt_settings TT_BUFFER *settings, uint8_t sequence, uint8_t TT_BUFFER *out) {
    if (!out || !settings || !tt_valid((const uint8_t TT_BUFFER *)settings)) return 0;
    out[0] = 0xD5;
    out[1] = 1;
    out[2] = sequence;
    copy_settings((const uint8_t TT_BUFFER *)settings, out + 3);
    out[7] = tt_crc8(out);
    return 1;
}

uint8_t tt_decode(const uint8_t TT_BUFFER *data, tt_settings TT_BUFFER *settings, uint8_t TT_BUFFER *sequence) {
    if (!data || !settings || !sequence) return 0;
    if (data[0] != 0xD5 || data[1] != 1 || data[7] != tt_crc8(data)) return 0;
    if (!tt_valid(data + 3)) return 0;
    copy_settings(data + 3, (uint8_t TT_BUFFER *)settings);
    *sequence = data[2];
    return 1;
}
