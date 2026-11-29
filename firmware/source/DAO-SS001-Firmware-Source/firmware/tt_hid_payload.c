#include "tt_hid_payload.h"

#if defined(__SDCC_mcs51)
#define TT_GAIN_ROM __code
#else
#define TT_GAIN_ROM
#endif

static const uint8_t TT_GAIN_ROM gain_lo[10] =
    {100, 200, 44, 144, 244, 88, 188, 32, 132, 232};
static const uint8_t TT_GAIN_ROM gain_hi[10] =
    {0, 0, 1, 1, 1, 2, 2, 3, 3, 3};
static const uint8_t TT_GAIN_ROM swap_mode_bits[4] = {0, 2, 1, 3};

#if defined(__SDCC_mcs51) && defined(SS001_TT_PAGED_BUFFER)
/* SDCC passes the first paged pointer in DPL and the second in a
 * static parameter byte. Check the entire input before writing output. */
uint8_t tt_hid_decode(const uint8_t TT_BUFFER *payload,
                      tt_settings TT_BUFFER *settings) __naked {
    (void)payload;
    (void)settings;
    __asm
        mov a,dpl
        jz 00003$
        mov r0,a
        mov a,_tt_hid_decode_PARM_2
        jz 00003$
        mov r1,a
        movx a,@r0
        cjne a,#0x74,00003$
        inc r0
        movx a,@r0
        cjne a,#1,00003$
        inc r0
        movx a,@r0
        mov r2,a
        anl a,#0xfc
        jnz 00003$
        inc r0
        movx a,@r0
        mov r3,a
        clr c
        subb a,#51
        jnc 00003$
        inc r0
        movx a,@r0
        mov r4,a
        inc r0
        movx a,@r0
        jnz 00003$
        inc r0
        movx a,@r0
        mov r5,a
        inc r0
        movx a,@r0
        mov r6,a

        ; The ten low bytes are distinct. Verify the corresponding high byte.
        mov dptr,#_gain_lo
        mov r7,#10
00001$:
        mov a,r7
        dec a
        movc a,@a+dptr
        xrl a,r5
        jz 00002$
        djnz r7,00001$
        sjmp 00003$
00002$:
        mov dptr,#_gain_hi
        mov a,r7
        dec a
        movc a,@a+dptr
        xrl a,r6
        jnz 00003$

        mov a,r7
        movx @r1,a
        inc r1
        mov a,r3
        movx @r1,a
        inc r1
        mov a,r4
        movx @r1,a
        inc r1
        mov dptr,#_swap_mode_bits
        mov a,r2
        movc a,@a+dptr
        movx @r1,a
        mov dpl,#1
        ret
00003$:
        mov dpl,#0
        ret
    __endasm;
}

uint8_t tt_hid_encode(const tt_settings TT_BUFFER *settings,
                      uint8_t TT_BUFFER *payload) __naked {
    (void)settings;
    (void)payload;
    __asm
        mov a,dpl
        jz 00001$
        mov r0,a
        mov a,_tt_hid_encode_PARM_2
        jz 00001$
        mov r1,a
        movx a,@r0
        dec a
        mov r7,a
        clr c
        subb a,#10
        jnc 00001$
        inc r0
        movx a,@r0
        mov r3,a
        clr c
        subb a,#51
        jnc 00001$
        inc r0
        movx a,@r0
        mov r4,a
        inc r0
        movx a,@r0
        mov r2,a
        anl a,#0xfc
        jnz 00001$

        mov a,#0x74
        movx @r1,a
        inc r1
        mov a,#1
        movx @r1,a
        inc r1
        mov dptr,#_swap_mode_bits
        mov a,r2
        movc a,@a+dptr
        movx @r1,a
        inc r1
        mov a,r3
        movx @r1,a
        inc r1
        mov a,r4
        movx @r1,a
        inc r1
        clr a
        movx @r1,a
        inc r1
        mov dptr,#_gain_lo
        mov a,r7
        movc a,@a+dptr
        movx @r1,a
        inc r1
        mov dptr,#_gain_hi
        mov a,r7
        movc a,@a+dptr
        movx @r1,a
        mov dpl,#1
        ret
00001$:
        mov dpl,#0
        ret
    __endasm;
}
#else
uint8_t tt_hid_decode(const uint8_t TT_BUFFER *payload, tt_settings TT_BUFFER *settings) {
    uint8_t index, gain_low, gain_high;
    if (!payload || !settings || payload[0] != 0x74 || payload[1] != 1 ||
        payload[3] > 50 || payload[5] != 0 || (payload[2] & 0xFC))
        return 0;

    gain_low = payload[6];
    gain_high = payload[7];
    for (index = 10; index-- > 0;) {
        if (gain_lo[index] == gain_low && gain_hi[index] == gain_high) break;
    }
    if (index == 255) return 0;
    settings->sensitivity = index + 1;
    settings->deadzone = payload[3];
    settings->hold_ms = payload[4];
    settings->digital = swap_mode_bits[payload[2]];
    return 1;
}

uint8_t tt_hid_encode(const tt_settings TT_BUFFER *settings, uint8_t TT_BUFFER *payload) {
    uint8_t index;
    if (!settings || !payload || (uint8_t)(settings->sensitivity - 1) >= 10 ||
        settings->deadzone > 50 || settings->digital > 3)
        return 0;

    index = settings->sensitivity - 1;
    payload[0] = 0x74;
    payload[1] = 1;
    payload[2] = swap_mode_bits[settings->digital];
    payload[3] = settings->deadzone;
    payload[4] = settings->hold_ms;
    payload[5] = 0;
    payload[6] = gain_lo[index];
    payload[7] = gain_hi[index];
    return 1;
}
#endif

