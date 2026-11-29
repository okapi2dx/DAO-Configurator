#include "tt_ep0.h"

#if defined(__SDCC_mcs51) && defined(SS001_TT_SMALL_RUNTIME) && SS001_TT_FEATURE_REPORT_ID == 0 && SS001_TT_FEATURE_INTERFACE == 1
/* Walk the eight setup bytes using the direct-RAM argument in DPL.
 * R7 carries the selected action until every remaining byte matches. */
uint8_t tt_ep0_route(const uint8_t TT_SETUP_RAM setup[8]) __naked {
    (void)setup;
    __asm
        mov a,dpl
        jz 00003$
        mov r0,a
        mov a,@r0
        inc r0
        cjne a,#0xa1,00001$
        mov a,@r0
        cjne a,#1,00003$
        mov r7,a
        sjmp 00002$
00001$:
        cjne a,#0x21,00003$
        mov a,@r0
        cjne a,#9,00003$
        mov r7,#2
00002$:
        inc r0
        mov a,@r0
        jnz 00003$
        inc r0
        mov a,@r0
        cjne a,#3,00003$
        inc r0
        mov a,@r0
        cjne a,#1,00003$
        inc r0
        mov a,@r0
        jnz 00003$
        inc r0
        mov a,@r0
        cjne a,#8,00003$
        inc r0
        mov a,@r0
        jnz 00003$
        mov dpl,r7
        ret
00003$:
        mov dpl,#0
        ret
    __endasm;
}
#else
uint8_t tt_ep0_route(const uint8_t TT_SETUP_RAM setup[8]) {
    uint8_t action;
    if (!setup) return TT_EP0_OEM;
    if (*setup == 0xA1 && setup[1] == 1) action = TT_EP0_GET;
    else if (*setup == 0x21 && setup[1] == 9) action = TT_EP0_SET;
    else return TT_EP0_OEM;
    if (setup[2] != SS001_TT_FEATURE_REPORT_ID || setup[3] != 3 ||
        setup[4] != SS001_TT_FEATURE_INTERFACE || setup[5] ||
        setup[6] != TT_HID_PAYLOAD_SIZE || setup[7]) return TT_EP0_OEM;
    return action;
}
#endif

#ifdef SS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE
uint8_t tt_ep0_prepare_get(const uint8_t TT_SETUP_RAM setup[8],
                           uint8_t TT_BUFFER *payload, uint8_t payload_capacity) {
    if (payload_capacity < TT_HID_PAYLOAD_SIZE ||
        tt_ep0_route(setup) != TT_EP0_GET)
        return 0;
    return tt_runtime_get(payload, TT_HID_PAYLOAD_SIZE);
}

uint8_t tt_ep0_complete_set(const uint8_t TT_SETUP_RAM setup[8],
                            const uint8_t TT_BUFFER *payload,
                            uint8_t received_length, uint8_t transfer_complete,
                            tt_runtime SS001_STATE *runtime) {
    if (!transfer_complete ||
        tt_ep0_route(setup) != TT_EP0_SET)
        return 0;
    return tt_runtime_save(runtime, payload, received_length);
}
#endif
