#include <assert.h>
#include <stdint.h>
#include <string.h>
#include "tt_runtime.h"

int main(void) {
    tt_runtime runtime;
    uint8_t axis = 0, buttons = 0;
    uint8_t payload[TT_HID_PAYLOAD_SIZE] = {0};
    memset(&runtime, 0xa5, sizeof(runtime));
    assert(tt_runtime_restore(&runtime, 127));
    assert(runtime.ready == 1);
    assert(runtime.position == 127);
    assert(runtime.sensitivity == SS001_TT_FIXED_SENSITIVITY);
    assert(runtime.deadzone == SS001_TT_FIXED_DEADZONE);
    assert(runtime.hold_ms == SS001_TT_FIXED_HOLD_MS);
    assert(runtime.mode == SS001_TT_FIXED_MODE);
    assert(runtime.fraction == 0 && runtime.pending == 0);
#ifndef SS001_TT_FIXED_ROM_MINIMAL
    assert(!tt_runtime_save(&runtime, payload, sizeof(payload)));
    assert(!tt_runtime_get(payload, sizeof(payload)));
#else
    (void)payload;
#endif
    assert(tt_runtime_step(&runtime, 0, 1, &axis, &buttons));
    if (SS001_TT_FIXED_MODE & 1) assert(axis == 127);
    else assert(axis == runtime.position);
#if SS001_TT_FIXED_DEADZONE == 0
    /* Every qualified edge passes, including back-to-back reversals. */
    for (int edge = 0; edge < 10; ++edge) {
        assert(tt_runtime_step(&runtime, 1, 1, &axis, &buttons));
        assert(runtime.pending == 0);
    }
    assert(runtime.position == (uint8_t)(127 +
           ((SS001_TT_FIXED_MODE & 2) ? -SS001_TT_FIXED_SENSITIVITY : SS001_TT_FIXED_SENSITIVITY)));
    for (int edge = 0; edge < 10; ++edge) {
        assert(tt_runtime_step(&runtime, -1, 1, &axis, &buttons));
        assert(runtime.pending == 0);
    }
    assert(runtime.position == 127);
    assert(runtime.fraction == 0);
#endif
#if SS001_TT_FIXED_HOLD_MS == 255
    /* A full 255 ms interval plus fractional carry can exceed uint8_t. */
    runtime.mode = 0;
    /* Firmware must use its compiled 255 ms limit even if RAM is altered. */
    runtime.hold_ms = 0;
    runtime.analog_age = 0;
    runtime.analog_direction = 1;
    runtime.hold_fraction = 9;
    runtime.position = 0;
    runtime.gate_remaining_ms = 0;
    runtime.pending = 0;
    runtime.gate_direction = 0;
    assert(tt_runtime_step(&runtime, 0, 255, &axis, &buttons));
    assert(runtime.position == 26);
    assert(runtime.hold_fraction == 4);
    assert(axis == ((SS001_TT_FIXED_MODE & 1) ? 127 : 26));
    /* Reverse direction must use the same wide accumulator and wrap axis. */
    runtime.analog_age = 0;
    runtime.analog_direction = -1;
    runtime.hold_fraction = 9;
    runtime.position = 3;
    assert(tt_runtime_step(&runtime, 0, 255, &axis, &buttons));
    assert(runtime.position == 233);
    assert(runtime.hold_fraction == 4);
    assert(axis == ((SS001_TT_FIXED_MODE & 1) ? 127 : 233));
#elif SS001_TT_FIXED_HOLD_MS > 0
    /* Hold duration is compiled into the motion path. */
    runtime.hold_ms = 0;
    runtime.analog_age = 0;
    runtime.analog_direction = 1;
    runtime.hold_fraction = 0;
    runtime.position = 0;
    runtime.gate_remaining_ms = 0;
    assert(tt_runtime_step(&runtime, 0, SS001_TT_FIXED_HOLD_MS, &axis, &buttons));
    assert(runtime.analog_age == SS001_TT_FIXED_HOLD_MS);
    assert(runtime.analog_direction == 0);
#else
    /* No synthetic motion survives an idle tick when hold is fixed to zero. */
    runtime.position = 127;
    assert(tt_runtime_step(&runtime, 0, 255, &axis, &buttons));
    assert(runtime.position == 127);
    assert(runtime.digital_direction == 0);
#if SS001_TT_FIXED_DEADZONE == 0 && (SS001_TT_FIXED_MODE & 1)
    assert(tt_runtime_step(&runtime, 1, 1, &axis, &buttons));
    assert(axis == 127);
    assert(buttons == ((SS001_TT_FIXED_MODE & 2) ? 0x20 : 0x10));
    assert(tt_runtime_step(&runtime, 0, 1, &axis, &buttons));
    assert(buttons == 0);
#endif
#endif
    return 0;
}
