#ifndef SS001_RESTART_TT_RUNTIME_H
#define SS001_RESTART_TT_RUNTIME_H

#include "tt_feature_service.h"

#if defined(SS001_TT_FIXED_ROM_MINIMAL) && !defined(SS001_TT_BUILD_FIXED)
#error Minimal fixed ROM build requires compile-time TT settings
#endif

#ifdef SS001_TT_BUILD_FIXED
#if !defined(SS001_TT_FIXED_SENSITIVITY) || !defined(SS001_TT_FIXED_DEADZONE) || \
    !defined(SS001_TT_FIXED_HOLD_MS) || !defined(SS001_TT_FIXED_MODE)
#error Fixed TT build requires all four settings
#endif
#if SS001_TT_FIXED_SENSITIVITY < 1 || SS001_TT_FIXED_SENSITIVITY > 10 || \
    SS001_TT_FIXED_DEADZONE < 0 || SS001_TT_FIXED_DEADZONE > 50 || \
    SS001_TT_FIXED_HOLD_MS < 0 || SS001_TT_FIXED_HOLD_MS > 255 || \
    SS001_TT_FIXED_MODE < 0 || SS001_TT_FIXED_MODE > 3
#error Fixed TT build settings outside supported range
#endif
#endif

#ifdef SS001_TT_SMALL_RUNTIME
#include "state_memory.h"
#define tt_runtime_restore tt_runtime_restore_small
#define tt_runtime_save tt_runtime_save_small
#define tt_runtime_step tt_runtime_step_small
#if defined(SS001_TT_FIXED_OUTPUT_ONLY)
#if !defined(SS001_TT_BUILD_FIXED) || !(SS001_TT_FIXED_MODE & 1)
#error Fixed output-only motion requires a fixed digital mode
#endif
typedef struct {
    uint16_t gate_remaining_ms;
    int8_t pending, gate_direction, digital_direction;
    uint8_t digital_age, ready;
} tt_runtime;
#else
typedef struct {
    uint16_t gate_remaining_ms;
    int8_t fraction, pending, gate_direction, analog_direction, digital_direction;
    uint8_t analog_age, digital_age, hold_fraction, position;
    uint8_t sensitivity, deadzone, hold_ms, mode;
    uint8_t ready;
} tt_runtime;
#endif
#ifdef SS001_TT_SMALL_RUNTIME_SINGLETON
#if !defined(__SDCC_mcs51) || !defined(SS001_COMPACT_IDATA_STATE)
#error The singleton requires the MCS-51 direct RAM / IDATA configuration
#endif
extern __data tt_runtime tt_small_state;
#endif
#else
#include "tt_motion.h"
typedef struct {
    ss001_tt_motion motion;
    ss001_tt_settings settings;
    uint8_t ready;
} tt_runtime;
#endif

/* Caller serializes USB requests, startup and qualified sensor/timer events.
 * Outputs use the Beef Board logical axis and button layout. */
uint8_t tt_runtime_restore(tt_runtime SS001_STATE *runtime, uint8_t position);
uint8_t tt_runtime_save(tt_runtime SS001_STATE *runtime, const uint8_t TT_BUFFER *payload, uint8_t length);
/* Return the persisted 8-byte Feature payload for a matching GET request. */
uint8_t tt_runtime_get(uint8_t TT_BUFFER *payload, uint8_t length);
#if defined(__SDCC_mcs51) && defined(SS001_TT_SMALL_RUNTIME)
#define TT_OUTPUT_BUFFER SS001_STATE
#else
#define TT_OUTPUT_BUFFER
#endif
uint8_t tt_runtime_step(tt_runtime SS001_STATE *runtime, int8_t transition, uint16_t elapsed_ms,
                        uint8_t TT_OUTPUT_BUFFER *axis, uint8_t TT_OUTPUT_BUFFER *buttons);

#endif
