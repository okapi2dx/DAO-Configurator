#include "tt_usb_service.h"
#if defined(SS001_TT_BUILD_FIXED) && defined(SS001_TT_FIXED_ROM_MINIMAL)
/* Fixed settings have no writable Feature report. Preserve OEM EP0 routing
 * without pulling in persistence, response buffers or candidate USB drivers. */
void tt_usb_cancel(tt_usb_transfer TT_BUFFER *transfer) {
    transfer->phase = TT_USB_IDLE;
}

uint8_t tt_usb_setup(tt_usb_transfer TT_BUFFER *transfer,
                     const uint8_t TT_SETUP_RAM *setup, uint16_t token) {
    (void)setup;
    transfer->token = token;
    transfer->phase = TT_USB_IDLE;
    return TT_EP0_OEM;
}

uint8_t tt_usb_service(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                       tt_runtime SS001_STATE *runtime) {
    (void)transfer;
    (void)token;
    (void)runtime;
    return TT_USB_NO_WORK;
}
#else
#ifdef SS001_EXPERIMENTAL_MP01006
#include "mp01006_usb_candidate.h"
#endif

void tt_usb_cancel(tt_usb_transfer TT_BUFFER *transfer) {
    transfer->phase = TT_USB_IDLE;
}

uint8_t tt_usb_setup(tt_usb_transfer TT_BUFFER *transfer,
                     const uint8_t TT_SETUP_RAM *setup, uint16_t token) {
    uint8_t action = tt_ep0_route(setup);
    transfer->token = token;
    transfer->phase = action;
    return action;
}

#ifdef SS001_EXPERIMENTAL_MP01006
uint8_t tt_usb_mp_receive(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                          uint8_t actual_length) {
    if (transfer->phase != TT_USB_OUT || transfer->token != token) return TT_USB_NO_WORK;
    if (actual_length != TT_HID_PAYLOAD_SIZE ||
        !ss001_mp_ep0_read_candidate(transfer->payload, actual_length, TT_HID_PAYLOAD_SIZE)) {
        transfer->phase = TT_USB_IDLE;
        ss001_mp_ep0_reject_candidate();
        return TT_USB_STALL;
    }
    transfer->phase = TT_USB_COMMIT;
    return TT_USB_STAGED;
}

uint8_t tt_usb_mp_reply(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                        tt_runtime SS001_STATE *runtime) {
    uint8_t result = tt_usb_service(transfer, token, runtime);
    if (result == TT_USB_SEND_DATA || result == TT_USB_SEND_STATUS)
        ss001_mp_ep0_send(transfer->payload,
                          result == TT_USB_SEND_DATA ? TT_HID_PAYLOAD_SIZE : 0);
    else if (result == TT_USB_STALL)
        ss001_mp_ep0_reject_candidate();
    return result;
}
#endif

uint8_t tt_usb_service(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                       tt_runtime SS001_STATE *runtime) {
    uint8_t phase = transfer->phase;
    if ((phase != TT_USB_IN && phase != TT_USB_COMMIT) || transfer->token != token)
        return TT_USB_NO_WORK;
    transfer->phase = TT_USB_IDLE;
    if (phase == TT_USB_IN)
        return tt_runtime_get(transfer->payload, TT_HID_PAYLOAD_SIZE) ?
               TT_USB_SEND_DATA : TT_USB_STALL;
    return tt_runtime_save(runtime, transfer->payload, TT_HID_PAYLOAD_SIZE) ?
           TT_USB_SEND_STATUS : TT_USB_STALL;
}
#endif
