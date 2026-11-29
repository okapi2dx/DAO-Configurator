#include "tt_runtime.h"

#ifdef SS001_TT_SMALL_RUNTIME
#ifdef SS001_TT_SMALL_RUNTIME_SINGLETON
__data tt_runtime tt_small_state;
#define STATE (&tt_small_state)
#else
#define STATE runtime
#endif

/* Compile fixed values into the motion path so the linker can eliminate
 * runtime setting loads in build-time configured firmware. */
#ifdef SS001_TT_BUILD_FIXED
#define TT_SENSITIVITY SS001_TT_FIXED_SENSITIVITY
#define TT_DEADZONE SS001_TT_FIXED_DEADZONE
#define TT_HOLD SS001_TT_FIXED_HOLD_MS
#define TT_MODE SS001_TT_FIXED_MODE
#else
#define TT_SENSITIVITY STATE->sensitivity
#define TT_DEADZONE STATE->deadzone
#define TT_HOLD STATE->hold_ms
#define TT_MODE STATE->mode
#endif

#if defined(SS001_TT_BUILD_FIXED) && SS001_TT_FIXED_DEADZONE == 0
#define TT_ZERO_DEADZONE 1
#else
#define TT_ZERO_DEADZONE 0
#endif

#if defined(SS001_TT_BUILD_FIXED) && SS001_TT_FIXED_HOLD_MS == 0
#define TT_ZERO_HOLD 1
#else
#define TT_ZERO_HOLD 0
#endif


#if defined(SS001_TT_BUILD_FIXED) && SS001_TT_FIXED_SENSITIVITY == 10
#define TT_UNIT_GAIN 1
#else
#define TT_UNIT_GAIN 0
#endif

#if defined(SS001_TT_BUILD_FIXED) && !(SS001_TT_FIXED_MODE & 1)
#define TT_ANALOG_ONLY 1
#else
#define TT_ANALOG_ONLY 0
#endif


#if defined(SS001_TT_FIXED_OUTPUT_ONLY)
#if !defined(SS001_TT_BUILD_FIXED) || !(SS001_TT_FIXED_MODE & 1)
#error Fixed output-only motion requires a fixed digital mode
#endif
#define TT_DIGITAL_OUTPUT_ONLY 1
#else
#define TT_DIGITAL_OUTPUT_ONLY 0
#endif

/* Called with a qualified encoder transition and elapsed milliseconds.
 * The OEM adapter owns event qualification, timing and HID report layout. */
static inline int8_t gate(
#ifndef SS001_TT_SMALL_RUNTIME_SINGLETON
    tt_runtime SS001_STATE *runtime,
#endif
    int8_t step) {
#if !TT_ZERO_DEADZONE
    int8_t pending;
#endif
    if (!step) return 0;
#if TT_ZERO_DEADZONE
    /* No threshold history or timeout is used when every edge is accepted. */
#ifndef SS001_TT_SMALL_RUNTIME_SINGLETON
    (void)runtime;
#endif
    return step;
#else
    if (!STATE->gate_remaining_ms) {
        STATE->gate_direction = 0;
        STATE->pending = 0;
    }
    STATE->gate_remaining_ms = 1001;
    pending = STATE->pending + step;
    /* The sign bit differs only for opposite signed directions. */
    if (pending && STATE->gate_direction && (int8_t)(STATE->gate_direction ^ pending) >= 0) {
        STATE->pending = 0;
        return pending;
    }
    /* With a deadzone in 0..50, the unsigned interval test accepts exactly
     * -deadzone..deadzone, including signed pending values near -128. */
    if ((uint8_t)(pending + TT_DEADZONE) > (uint8_t)(TT_DEADZONE * 2)) {
        STATE->gate_direction = pending < 0 ? -1 : 1;
        STATE->pending = 0;
        return STATE->gate_direction;
    }
    STATE->pending = pending;
    return 0;
#endif
}

/* Measure ages only up to the hold limit. Both users compare against the
 * same limit, which stays constant until apply() resets the ages. */
#if !TT_ZERO_HOLD
#ifdef SS001_TT_BUILD_FIXED
#define AGE(previous, elapsed) age(previous, elapsed)
static inline uint8_t age(uint8_t previous, uint16_t elapsed) {
    uint8_t remaining = TT_HOLD - previous;
    return elapsed >= remaining ? TT_HOLD : previous + (uint8_t)elapsed;
}
#else
#define AGE(previous, elapsed) age(previous, elapsed, STATE->hold_ms)
static uint8_t age(uint8_t previous, uint16_t elapsed, uint8_t limit) {
    uint8_t remaining = limit - previous;
    return elapsed >= remaining ? limit : previous + (uint8_t)elapsed;
}
#endif
#endif

uint8_t tt_runtime_step(tt_runtime SS001_STATE *runtime, int8_t transition, uint16_t elapsed_ms,
                        uint8_t TT_OUTPUT_BUFFER *axis, uint8_t TT_OUTPUT_BUFFER *buttons) {
    int8_t accepted;
#if !TT_DIGITAL_OUTPUT_ONLY
    int8_t scaled = 0;
#if !TT_UNIT_GAIN
    int8_t fraction;
#endif
#if !TT_ZERO_HOLD
    uint8_t previous_age, hold, advance;
#endif
#endif
#if TT_ZERO_HOLD && TT_ZERO_DEADZONE
    (void)elapsed_ms;
#endif
#ifdef SS001_TT_SMALL_RUNTIME_SINGLETON
    if (runtime != STATE) return 0;
#else
    if (!runtime) return 0;
#endif
    if (!STATE->ready || !axis || !buttons ||
        transition < -1 || transition > 1) return 0;

#if !TT_ZERO_HOLD && !TT_DIGITAL_OUTPUT_ONLY
    previous_age = STATE->analog_age;
    STATE->analog_age = AGE(previous_age, elapsed_ms);
#endif
#if !TT_ZERO_DEADZONE
    STATE->gate_remaining_ms = elapsed_ms >= STATE->gate_remaining_ms ?
                               0 : STATE->gate_remaining_ms - elapsed_ms;
#endif
    if (TT_MODE & 2) transition = -transition;
    accepted = gate(
#ifndef SS001_TT_SMALL_RUNTIME_SINGLETON
        runtime,
#endif
        transition);

#if !TT_DIGITAL_OUTPUT_ONLY
    /* Legal sensitivity gains are exact tenths, at most one axis step per
     * event. Keep the signed fractional carry across reversals. */
#if TT_UNIT_GAIN
    /* Every accepted edge is +/-1 and a gain of 10 means exactly one step. */
    scaled = accepted;
#else
    fraction = STATE->fraction;
    if (accepted < 0) fraction -= (int8_t)TT_SENSITIVITY;
    else if (accepted) fraction += (int8_t)TT_SENSITIVITY;
    if (fraction >= 10) {
        fraction -= 10;
        scaled = 1;
    } else if (fraction < -9) {
        fraction += 10;
        scaled = -1;
    }
    STATE->fraction = fraction;
#endif
    if (scaled) {
        STATE->position += scaled;
#if !TT_ZERO_HOLD
        STATE->analog_direction = scaled;
        STATE->analog_age = STATE->hold_fraction = 0;
#endif
    } else {
#if !TT_ZERO_HOLD
        if (STATE->gate_direction && STATE->pending &&
            (int8_t)(STATE->gate_direction ^ STATE->pending) < 0) {
            STATE->analog_direction = 0;
            STATE->hold_fraction = 0;
        }
        if (STATE->analog_direction) {
            /* Consume whole tens first, so the 255 ms delta and the
             * fractional carry cannot overflow an 8-bit accumulator. */
            advance = STATE->analog_age - previous_age;
            while (advance >= 10) {
                STATE->position += STATE->analog_direction;
                advance -= 10;
            }
            hold = STATE->hold_fraction + advance;
            /* hold_fraction and advance are both below ten here, so at
             * most one additional position step is possible. */
            if (hold >= 10) {
                STATE->position += STATE->analog_direction;
                hold -= 10;
            }
            STATE->hold_fraction = hold;
            if (STATE->analog_age == TT_HOLD) STATE->analog_direction = 0;
        }
#endif
    }
#endif
#if !TT_ANALOG_ONLY
    if (accepted) {
        STATE->digital_direction = accepted;
#if !TT_ZERO_HOLD
        STATE->digital_age = 0;
#endif
    } else {
#if TT_ZERO_HOLD
        STATE->digital_direction = 0;
#else
        STATE->digital_age = AGE(STATE->digital_age, elapsed_ms);
        if (STATE->digital_age == TT_HOLD) STATE->digital_direction = 0;
#endif
    }
#endif
#if !TT_DIGITAL_OUTPUT_ONLY
    *axis = STATE->position;
#endif
    *buttons = 0;
    if (TT_MODE & 1) {
        *axis = 127;
        if (STATE->digital_direction > 0) *buttons = 0x10;
        else if (STATE->digital_direction < 0) *buttons = 0x20;
    }
    return 1;
}
#endif
