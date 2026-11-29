#include "tt_feature_service.h"
#include "tt_persist.h"

uint8_t tt_feature_set(const uint8_t TT_BUFFER *payload, uint8_t length) {
    tt_settings TT_BUFFER decoded;
    if (length != TT_HID_PAYLOAD_SIZE ||
        !tt_hid_decode(payload, &decoded))
        return 0;
    return tt_persist_save(&decoded);
}

uint8_t tt_feature_get(uint8_t TT_BUFFER *payload, uint8_t length) {
    tt_settings TT_BUFFER restored;
    if (!payload || length != TT_HID_PAYLOAD_SIZE ||
        !tt_persist_load(&restored))
        return 0;
    return tt_hid_encode(&restored, payload);
}
