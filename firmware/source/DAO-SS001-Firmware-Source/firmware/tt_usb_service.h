#ifndef SS001_TT_USB_SERVICE_H
#define SS001_TT_USB_SERVICE_H
#include "tt_ep0.h"
#include "tt_runtime.h"

enum { TT_USB_IDLE = TT_EP0_OEM, TT_USB_IN = TT_EP0_GET,
       TT_USB_OUT = TT_EP0_SET, TT_USB_COMMIT };
enum { TT_USB_NO_WORK, TT_USB_SEND_DATA, TT_USB_SEND_STATUS, TT_USB_STALL, TT_USB_STAGED };

typedef struct {
    uint16_t token;
    uint8_t phase;
    uint8_t payload[TT_HID_PAYLOAD_SIZE];
} tt_usb_transfer;

/* Initialize and call on bus reset. Every SETUP supersedes the previous
 * transfer. Call setup for all requests, including requests handed to OEM. */
void tt_usb_cancel(tt_usb_transfer TT_BUFFER *transfer);
uint8_t tt_usb_setup(tt_usb_transfer TT_BUFFER *transfer,
                     const uint8_t TT_SETUP_RAM *setup, uint16_t token);
/* Foreground only. Serialize with setup/OUT/reset and all EEPROM users.
 * SEND_DATA exposes transfer->payload until the next setup/reset. The caller
 * queues the 8-byte IN packet or zero-length status only for this token. */
uint8_t tt_usb_service(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                       tt_runtime SS001_STATE *runtime);
#ifdef SS001_EXPERIMENTAL_MP01006
/* Call from the normal-mode USB hook once OUT length has been independently
 * established. Return NO_WORK for a stale event, STALL for invalid length
 * or data, or STAGED after capturing the packet. */
uint8_t tt_usb_mp_receive(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                          uint8_t actual_length);
/* Call with foreground bus ownership and verified EP0 transmit readiness. */
uint8_t tt_usb_mp_reply(tt_usb_transfer TT_BUFFER *transfer, uint16_t token,
                        tt_runtime SS001_STATE *runtime);
#endif
#endif
