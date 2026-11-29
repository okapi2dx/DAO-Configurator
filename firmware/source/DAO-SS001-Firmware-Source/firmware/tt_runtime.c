#include "tt_runtime.h"
#include "tt_persist.h"

#ifdef SS001_TT_SMALL_RUNTIME_SINGLETON
#define RUNTIME_MATCHES(runtime) ((runtime) == &tt_small_state)
#define RUNTIME_STATE(runtime) (&tt_small_state)
#define APPLY(runtime, settings, position) apply(settings, position)
#else
#define RUNTIME_MATCHES(runtime) ((runtime) != 0)
#define RUNTIME_STATE(runtime) (runtime)
#define APPLY(runtime, settings, position) apply(runtime, settings, position)
#endif

#if defined(SS001_TT_FIXED_OUTPUT_ONLY) && defined(SS001_TT_SMALL_RUNTIME)
/* Fixed digital output needs only gate and digital hold state. */
#elif defined(SS001_TT_SMALL_RUNTIME)
#if defined(SS001_TT_PAGED_BUFFER) && defined(SS001_TT_SMALL_RUNTIME_SINGLETON)
#include <stddef.h>

/* The transient counters precede position. The next four bytes have the
 * same byte layout as tt_settings (with digital stored in mode). */
typedef char tt_paged_apply_layout[
    offsetof(tt_runtime, position) == 10 &&
    offsetof(tt_runtime, sensitivity) == 11 &&
    offsetof(tt_runtime, deadzone) == 12 &&
    offsetof(tt_runtime, hold_ms) == 13 &&
    offsetof(tt_runtime, mode) == 14 &&
    offsetof(tt_runtime, ready) == 15 &&
    sizeof(tt_settings) == 4 &&
    offsetof(tt_settings, sensitivity) == 0 &&
    offsetof(tt_settings, deadzone) == 1 &&
    offsetof(tt_settings, hold_ms) == 2 &&
    offsetof(tt_settings, digital) == 3 ? 1 : -1
];

static uint8_t apply(const tt_settings TT_BUFFER *settings, uint8_t position) {
    uint8_t TT_BUFFER *dst = (uint8_t TT_BUFFER *)&tt_small_state;
#if defined(SS001_TT_BUILD_FIXED) && defined(SS001_TT_FIXED_ROM_MINIMAL) && defined(SS001_TT_PAGED_BUFFER) && defined(SS001_TT_SMALL_RUNTIME_SINGLETON)
    (void)settings;
#else
    const uint8_t TT_BUFFER *src = (const uint8_t TT_BUFFER *)settings;
#endif
    uint8_t count = offsetof(tt_runtime, position);
    do {
        *dst++ = 0;
    } while (--count);
    *dst++ = position;
#if defined(SS001_TT_BUILD_FIXED) && defined(SS001_TT_FIXED_ROM_MINIMAL) && defined(SS001_TT_PAGED_BUFFER) && defined(SS001_TT_SMALL_RUNTIME_SINGLETON)
    *dst++ = SS001_TT_FIXED_SENSITIVITY;
    *dst++ = SS001_TT_FIXED_DEADZONE;
    *dst++ = SS001_TT_FIXED_HOLD_MS;
    *dst++ = SS001_TT_FIXED_MODE;
#else
    count = sizeof(tt_settings);
    do {
        *dst++ = *src++;
    } while (--count);
#endif
    *dst = 1;
    return 1;
}
#else
static uint8_t apply(
#ifndef SS001_TT_SMALL_RUNTIME_SINGLETON
                     tt_runtime SS001_STATE *runtime,
#endif
                     const tt_settings TT_BUFFER *settings,
                     uint8_t position) {
#ifdef SS001_TT_SMALL_RUNTIME_SINGLETON
    tt_runtime __data *state = &tt_small_state;
#else
    tt_runtime SS001_STATE *state = runtime;
#endif
    state->sensitivity = settings->sensitivity;
    state->deadzone = settings->deadzone;
    state->hold_ms = settings->hold_ms;
    state->mode = settings->digital;
    state->position = position;
    state->gate_remaining_ms = 0;
    state->fraction = state->pending = 0;
    state->gate_direction = state->analog_direction = state->digital_direction = 0;
    state->analog_age = state->digital_age = state->hold_fraction = 0;
    state->ready = 1;
    return 1;
}
#endif
#else
static uint8_t apply(tt_runtime SS001_STATE *runtime, const tt_settings TT_BUFFER *settings,
                     uint8_t position) {
    runtime->settings.flags = ((settings->digital >> 1) & 1) |
                              ((settings->digital << 1) & 2);
    runtime->settings.deadzone_counts = settings->deadzone;
    runtime->settings.hold_ms = settings->hold_ms;
    runtime->settings.delay_ms = 0;
    runtime->settings.gain_milli = (uint16_t)settings->sensitivity * 100u;
    runtime->ready = ss001_tt_motion_init(&runtime->motion, &runtime->settings, position);
    return runtime->ready;
}
#endif

uint8_t tt_runtime_restore(tt_runtime SS001_STATE *runtime, uint8_t position) {
#if defined(SS001_TT_FIXED_OUTPUT_ONLY) && defined(SS001_TT_SMALL_RUNTIME)
    (void)position;
    if (!RUNTIME_MATCHES(runtime)) return 0;
    RUNTIME_STATE(runtime)->gate_remaining_ms = 0;
    RUNTIME_STATE(runtime)->pending = 0;
    RUNTIME_STATE(runtime)->gate_direction = 0;
    RUNTIME_STATE(runtime)->digital_direction = 0;
    RUNTIME_STATE(runtime)->digital_age = 0;
    RUNTIME_STATE(runtime)->ready = 1;
    return 1;
#elif defined(SS001_TT_BUILD_FIXED)
#if !defined(SS001_TT_FIXED_ROM_MINIMAL) || !defined(SS001_TT_PAGED_BUFFER) || !defined(SS001_TT_SMALL_RUNTIME_SINGLETON)
    tt_settings TT_BUFFER fixed;
#endif
    if (!RUNTIME_MATCHES(runtime)) return 0;
#if defined(SS001_TT_FIXED_ROM_MINIMAL) && defined(SS001_TT_PAGED_BUFFER) && defined(SS001_TT_SMALL_RUNTIME_SINGLETON)
    return APPLY(runtime, 0, position);
#else
    fixed.sensitivity = SS001_TT_FIXED_SENSITIVITY;
    fixed.deadzone = SS001_TT_FIXED_DEADZONE;
    fixed.hold_ms = SS001_TT_FIXED_HOLD_MS;
    fixed.digital = SS001_TT_FIXED_MODE;
    return APPLY(runtime, &fixed, position);
#endif
#else
    tt_settings TT_BUFFER restored;
    if (!RUNTIME_MATCHES(runtime)) return 0;
    RUNTIME_STATE(runtime)->ready = 0;
    if (!tt_persist_load(&restored)) return 0;
    return APPLY(runtime, &restored, position);
#endif
}

#ifdef SS001_TT_BUILD_FIXED
/* Build-time settings are immutable. SET/GET are deliberately unsupported. */
#ifndef SS001_TT_FIXED_ROM_MINIMAL
uint8_t tt_runtime_save(tt_runtime SS001_STATE *runtime, const uint8_t TT_BUFFER *payload, uint8_t length) {
    (void)runtime;
    (void)payload;
    (void)length;
    return 0;
}

uint8_t tt_runtime_get(uint8_t TT_BUFFER *payload, uint8_t length) {
    (void)payload;
    (void)length;
    return 0;
}
#endif
#else
uint8_t tt_runtime_save(tt_runtime SS001_STATE *runtime, const uint8_t TT_BUFFER *payload, uint8_t length) {
    tt_settings TT_BUFFER decoded;
    if (!RUNTIME_MATCHES(runtime) || !RUNTIME_STATE(runtime)->ready || length != TT_HID_PAYLOAD_SIZE ||
        !tt_hid_decode(payload, &decoded) || !tt_persist_save(&decoded))
        return 0;
    /* Keep the current analog position, while restarting direction and hold. */
#ifdef SS001_TT_SMALL_RUNTIME
    return APPLY(runtime, &decoded, RUNTIME_STATE(runtime)->position);
#else
    return apply(runtime, &decoded, runtime->motion.position);
#endif
}

uint8_t tt_runtime_get(uint8_t TT_BUFFER *payload, uint8_t length) {
    tt_settings TT_BUFFER restored;
    if (!payload || length != TT_HID_PAYLOAD_SIZE || !tt_persist_load(&restored))
        return 0;
    return tt_hid_encode(&restored, payload);
}
#endif

#ifndef SS001_TT_SMALL_RUNTIME
uint8_t tt_runtime_step(tt_runtime SS001_STATE *runtime, int8_t transition, uint16_t elapsed_ms,
                        uint8_t *axis, uint8_t *buttons) {
    if (!runtime || !runtime->ready || !axis || !buttons ||
        !ss001_tt_motion_update(&runtime->motion, &runtime->settings, transition, elapsed_ms))
        return 0;
#if defined(SS001_TT_INLINE_IMMEDIATE_OUTPUT)
    if (runtime->settings.flags & SS001_TT_DIGITAL) {
        *axis = 127;
        *buttons = runtime->motion.delay.output_direction == 2 ? 0x10 :
                   runtime->motion.delay.output_direction == 0 ? 0x20 : 0;
    } else {
        *axis = runtime->motion.delay.output_position;
        *buttons = 0;
    }
#else
    *axis = ss001_tt_motion_axis(&runtime->motion, &runtime->settings);
    *buttons = ss001_tt_motion_buttons(&runtime->motion, &runtime->settings);
#endif
    return 1;
}
#endif
