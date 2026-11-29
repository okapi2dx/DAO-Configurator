#ifndef SS001_RESTART_TT_FEATURE_SERVICE_H
#define SS001_RESTART_TT_FEATURE_SERVICE_H

#include "tt_hid_payload.h"

/* Compact SS001-specific Feature payload (8 bytes excluding Report ID).
 * The OEM USB bridge must validate Report ID, transfer completion and
 * actual received length before invoking these functions.
 * Beef Board's native Config report uses a different, versioned layout.
 */
uint8_t tt_feature_set(const uint8_t TT_BUFFER *payload, uint8_t length);
uint8_t tt_feature_get(uint8_t TT_BUFFER *payload, uint8_t length);

#endif
