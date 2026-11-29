#ifndef SS001_RESTART_TT_HID_PAYLOAD_H
#define SS001_RESTART_TT_HID_PAYLOAD_H

#include "tt_codec.h"

#define TT_HID_PAYLOAD_SIZE 8

/* Offline parser for the legacy SS001-specific 8-byte profile (0x74/01).
 * The current Beef Board Configurator normal Config report is a separate
 * versioned struct, typically 125..138 bytes. An SS001-specific device
 * path and OEM descriptor/EP0 bridge are still required for integration.
 * Reverse uses flag bit 0 and digital uses bit 1; delay must be zero.
 * SS001-specific deadzone on this wire is limited to 0..50.
 */
uint8_t tt_hid_decode(const uint8_t TT_BUFFER *payload, tt_settings TT_BUFFER *settings);
uint8_t tt_hid_encode(const tt_settings TT_BUFFER *settings, uint8_t TT_BUFFER *payload);

#endif
