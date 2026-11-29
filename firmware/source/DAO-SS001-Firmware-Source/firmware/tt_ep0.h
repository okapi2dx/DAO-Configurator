#ifndef SS001_TT_EP0_H
#define SS001_TT_EP0_H
#include "tt_hid_payload.h"

/* Select the exact Feature report ID installed in the OEM HID descriptor. */
#ifndef SS001_TT_FEATURE_REPORT_ID
#define SS001_TT_FEATURE_REPORT_ID 0
#endif

/* The active OEM descriptor selects the HID interface for this report.
 * Interface 1 is the historical gamepad candidate. Interface 2 (MI_02)
 * must be selected only if its descriptor is extended for this Feature. */
#ifndef SS001_TT_FEATURE_INTERFACE
#define SS001_TT_FEATURE_INTERFACE 1
#endif
#if SS001_TT_FEATURE_INTERFACE > 2
#error Unsupported SS001 Feature interface
#endif
#if SS001_TT_FEATURE_REPORT_ID != 0 && SS001_TT_FEATURE_REPORT_ID != 1
#error Unsupported SS001 Feature report ID
#endif

#ifdef __SDCC_mcs51
#define TT_SETUP_RAM __data
#else
#define TT_SETUP_RAM
#endif

/* The OEM stages SETUP in direct IRAM at addresses 0x4A..0x51. */
enum { TT_EP0_OEM, TT_EP0_GET, TT_EP0_SET };
/* Call only for a complete SETUP packet in the normal-mode configuration.
 * SET identifies a pending data stage. It never commits an EEPROM write. */
uint8_t tt_ep0_route(const uint8_t TT_SETUP_RAM setup[8]);
/* Call after a qualified USB bridge reports actual data-stage completion.
 * Never infer received_length from SETUP.wLength or a pending IRQ bit. */
#ifdef SS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE
#include "tt_runtime.h"
/* Prepare exactly one compact Feature GET response after SETUP validation. */
uint8_t tt_ep0_prepare_get(const uint8_t TT_SETUP_RAM setup[8],
                           uint8_t TT_BUFFER *payload, uint8_t payload_capacity);
uint8_t tt_ep0_complete_set(const uint8_t TT_SETUP_RAM setup[8],
                            const uint8_t TT_BUFFER *payload,
                            uint8_t received_length, uint8_t transfer_complete,
                            tt_runtime SS001_STATE *runtime);
#endif
#endif
