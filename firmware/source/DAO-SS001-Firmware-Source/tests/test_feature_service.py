"""Offline SET/GET integration for the SS001-specific compact Feature report.

This does not simulate OEM USB control transfers or certify EEPROM addresses.
"""

import ctypes
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

from test_persist import FAKE_SLOT_IO


Bytes8 = ctypes.c_uint8 * 8


class FeatureServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gcc = shutil.which("gcc")
        if not gcc:
            raise unittest.SkipTest("gcc unavailable")
        root = Path(__file__).resolve().parents[1]
        cls.tempdir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        adapter = Path(cls.tempdir.name) / "slot_io.c"
        adapter.write_text(FAKE_SLOT_IO, encoding="ascii")
        motion = root.parent / "outputs" / "ss001-firmware" / "src"
        runtime_fixture = Path(cls.tempdir.name) / "runtime_fixture.c"
        runtime_fixture.write_text(r"""
#include "tt_runtime.h"
#include "tt_ep0.h"
static tt_runtime runtime;
uint8_t test_restore(void) { return tt_runtime_restore(&runtime, 127); }
uint8_t test_save(const uint8_t *data) { return tt_runtime_save(&runtime, data, 8); }
uint8_t test_runtime_get(uint8_t *data, uint8_t length) {
    return tt_runtime_get(data, length);
}
uint16_t test_step(int8_t direction, uint16_t ms) {
    uint8_t axis, buttons;
    if (!tt_runtime_step(&runtime, direction, ms, &axis, &buttons)) return 0xffff;
    return axis | ((uint16_t)buttons << 8);
}
uint8_t test_ep0_commit(const uint8_t *setup, const uint8_t *payload,
                        uint8_t received, uint8_t complete) {
    return tt_ep0_complete_set(setup, payload, received, complete, &runtime);
}
uint8_t test_ep0_prepare_get(const uint8_t *setup, uint8_t *payload,
                             uint8_t capacity) {
    return tt_ep0_prepare_get(setup, payload, capacity);
}
""", encoding="ascii")
        dll = Path(cls.tempdir.name) / "tt_feature.dll"
        command = [
            gcc, "-shared", "-O2", "-DSS001_TT_COMPACT_HISTORY",
            "-DSS001_PC_NO_INPUT_DELAY_PROBE", "-DSS001_TT_INLINE_IMMEDIATE_OUTPUT",
            "-DSS001_TT_TRUST_INITIALIZED_SETTINGS",
            "-DSS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE",
            "-I", str(root / "firmware"),
            "-I", str(motion), str(adapter), str(runtime_fixture),
            *(str(root / "firmware" / name) for name in (
                "tt_codec.c", "tt_journal.c", "tt_persist.c",
                "tt_hid_payload.c", "tt_feature_service.c", "tt_ep0.c", "tt_runtime.c",
            )),
        ]
        subprocess.run(command + [
            str(motion / "tt_motion.c"), str(root / "firmware" / "tt_motion_settings_valid.c"),
            "-o", str(dll),
        ], check=True, capture_output=True, text=True)
        compact_dll = dll.with_name("tt_feature_small.dll")
        subprocess.run(command + [
            "-DSS001_TT_SMALL_RUNTIME", str(root / "firmware" / "tt_small_motion.c"),
            "-o", str(compact_dll),
        ], check=True, capture_output=True, text=True)
        cls.compact = ctypes.CDLL(str(compact_dll))
        cls.lib = ctypes.CDLL(str(dll))
        cls.lib.fake_reset.argtypes = []
        cls.lib.fake_reset.restype = None
        cls.lib.tt_feature_set.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
        cls.lib.tt_feature_set.restype = ctypes.c_uint8
        cls.lib.tt_feature_get.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
        cls.lib.tt_feature_get.restype = ctypes.c_uint8
        cls.writes = ctypes.c_uint8.in_dll(cls.lib, "fake_writes")
        cls.failure = ctypes.c_uint8.in_dll(cls.lib, "fake_write_fail_after")
        cls.readback_corrupt = ctypes.c_uint8.in_dll(cls.lib, "fake_corrupt_after_write")
        cls.eeprom = (ctypes.c_uint8 * 16).in_dll(cls.lib, "fake_eeprom")
        cls.read_fail = ctypes.c_uint8.in_dll(cls.lib, "fake_read_fail")

    @classmethod
    def tearDownClass(cls):
        cls.tempdir.cleanup()

    def setUp(self):
        self.lib.fake_reset()

    def test_small_motion_matches_reference_across_modes_and_timer_boundaries(self):
        for lib in (self.lib, self.compact):
            lib.test_step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
            lib.test_step.restype = ctypes.c_uint16
            lib.test_save.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
            lib.test_save.restype = ctypes.c_uint8
        random_events = random.Random(0x8051)
        events = [(1, 0)] * 60 + [(-1, 0)] * 60
        events += [(step, interval) for interval in (0, 1, 9, 10, 254, 255, 256, 1000, 1001, 65535)
                   for step in (1, 0, -1, 0)]
        events += [(random_events.choice((-1, 0, 1)), random_events.randrange(20))
                   for _ in range(160)]
        for sensitivity in range(1, 11):
            gain = sensitivity * 100
            for mode in range(4):
                for deadzone in (0, 1, 25, 50):
                    for hold in (0, 1, 9, 10, 255):
                        wire = Bytes8(0x74, 1, mode, deadzone, hold, 0, gain & 255, gain >> 8)
                        for lib in (self.lib, self.compact):
                            lib.fake_reset()
                            self.assertEqual(lib.test_restore(), 1)
                            self.assertEqual(lib.test_save(wire), 1)
                        for event in events:
                            reference = self.lib.test_step(*event)
                            self.assertEqual(self.compact.test_step(*event), reference,
                                             (sensitivity, mode, deadzone, hold, event))

    def set_wire(self, data, length=8):
        return self.lib.tt_feature_set((ctypes.c_uint8 * len(data)).from_buffer_copy(data), length)

    def get_wire(self, length=8):
        result = Bytes8(*([0xEE] * 8))
        success = self.lib.tt_feature_get(result, length)
        return success, bytes(result)

    def test_ep0_only_claims_matching_normal_mode_setup(self):
        route = self.lib.tt_ep0_route
        route.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
        route.restype = ctypes.c_uint8
        self.assertEqual(route(None), 0)
        for header, request, action in ((0xA1, 1, 1), (0x21, 9, 2)):
            packet = Bytes8(header, request, 0, 3, 1, 0, 8, 0)
            self.assertEqual(route(packet), action)
            for offset in range(8):
                for bit in range(8):
                    changed = Bytes8.from_buffer_copy(packet)
                    changed[offset] ^= 1 << bit
                    self.assertEqual(route(changed), 0)
        self.assertEqual(self.writes.value, 0)

    def test_numbered_feature_id_one_routes_only_its_own_report(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tempdir:
            dll = Path(tempdir) / "numbered_ep0.dll"
            gcc = shutil.which("gcc")
            subprocess.run([
                gcc, "-shared", "-O2", "-DSS001_TT_FEATURE_REPORT_ID=1",
                "-I", str(root / "firmware"), "-o", str(dll),
                str(root / "firmware" / "tt_ep0.c"),
            ], check=True, capture_output=True, text=True)
            numbered = ctypes.CDLL(str(dll))
            numbered.tt_ep0_route.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
            numbered.tt_ep0_route.restype = ctypes.c_uint8
            for request_type, request, action in ((0xA1, 1, 1), (0x21, 9, 2)):
                packet = Bytes8(request_type, request, 1, 3, 1, 0, 8, 0)
                self.assertEqual(numbered.tt_ep0_route(packet), action)
                packet[2] = 0
                self.assertEqual(numbered.tt_ep0_route(packet), 0)

    def test_interface_two_feature_route_requires_explicit_build_selection(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tempdir:
            dll = Path(tempdir) / "interface_two_ep0.dll"
            gcc = shutil.which("gcc")
            subprocess.run([
                gcc, "-shared", "-O2", "-DSS001_TT_FEATURE_INTERFACE=2",
                "-I", str(root / "firmware"), "-o", str(dll),
                str(root / "firmware" / "tt_ep0.c"),
            ], check=True, capture_output=True, text=True)
            selected = ctypes.CDLL(str(dll))
            selected.tt_ep0_route.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
            selected.tt_ep0_route.restype = ctypes.c_uint8
            for request_type, request, action in ((0xA1, 1, 1), (0x21, 9, 2)):
                packet = Bytes8(request_type, request, 0, 3, 2, 0, 8, 0)
                self.assertEqual(selected.tt_ep0_route(packet), action)
                packet[4] = 1
                self.assertEqual(selected.tt_ep0_route(packet), 0)

    def test_numbered_feature_id_one_bridges_exact_set_and_get(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tempdir:
            stub = Path(tempdir) / "bridge_stub.c"
            stub.write_text(r"""
#include "tt_runtime.h"
static uint8_t saved[TT_HID_PAYLOAD_SIZE];
static uint8_t writes;
uint8_t tt_runtime_save(tt_runtime *runtime, const uint8_t *payload, uint8_t length) {
    uint8_t i;
    (void)runtime;
    if (length != TT_HID_PAYLOAD_SIZE) return 0;
    for (i = 0; i < length; ++i) saved[i] = payload[i];
    ++writes;
    return 1;
}
uint8_t tt_runtime_get(uint8_t *payload, uint8_t length) {
    uint8_t i;
    if (length != TT_HID_PAYLOAD_SIZE) return 0;
    for (i = 0; i < length; ++i) payload[i] = saved[i];
    return 1;
}
uint8_t test_writes(void) { return writes; }
""", encoding="ascii")
            dll = Path(tempdir) / "numbered_bridge.dll"
            subprocess.run([
                shutil.which("gcc"), "-shared", "-O2",
                "-DSS001_TT_FEATURE_REPORT_ID=1",
                "-DSS001_TT_EXPERIMENTAL_EP0_SET_BRIDGE",
                "-I", str(root / "firmware"),
                "-I", str(root.parent / "outputs" / "ss001-firmware" / "src"),
                "-o", str(dll),
                str(root / "firmware" / "tt_ep0.c"), str(stub),
            ], check=True, capture_output=True, text=True)
            lib = ctypes.CDLL(str(dll))
            lib.tt_ep0_complete_set.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8, ctypes.c_uint8,
                ctypes.c_void_p]
            lib.tt_ep0_complete_set.restype = ctypes.c_uint8
            lib.tt_ep0_prepare_get.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
            lib.tt_ep0_prepare_get.restype = ctypes.c_uint8
            set_setup = Bytes8(0x21, 9, 1, 3, 1, 0, 8, 0)
            get_setup = Bytes8(0xA1, 1, 1, 3, 1, 0, 8, 0)
            payload = Bytes8(0x74, 1, 2, 25, 10, 0, 244, 1)
            state = ctypes.create_string_buffer(128)
            self.assertEqual(lib.tt_ep0_complete_set(set_setup, payload, 8, 0, state), 0)
            self.assertEqual(lib.tt_ep0_complete_set(set_setup, payload, 7, 1, state), 0)
            self.assertEqual(lib.test_writes(), 0)
            self.assertEqual(lib.tt_ep0_complete_set(set_setup, payload, 8, 1, state), 1)
            self.assertEqual(lib.test_writes(), 1)
            output = Bytes8()
            self.assertEqual(lib.tt_ep0_prepare_get(get_setup, output, 8), 1)
            self.assertEqual(bytes(output), bytes(payload))
            get_setup[2] = 0
            self.assertEqual(lib.tt_ep0_prepare_get(get_setup, output, 8), 0)

    def test_completed_set_requires_exact_received_length_and_setup(self):
        commit = self.lib.test_ep0_commit
        commit.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                           ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8, ctypes.c_uint8]
        commit.restype = ctypes.c_uint8
        setup = Bytes8(0x21, 9, 0, 3, 1, 0, 8, 0)
        payload = Bytes8(0x74, 1, 3, 0, 20, 0, 232, 3)
        self.assertEqual(self.lib.test_restore(), 1)
        for completed in (0, 1):
            for received in (0, 7, 8, 9, 20):
                if completed == 1 and received == 8:
                    continue
                self.assertEqual(commit(setup, payload, received, completed), 0)
                self.assertEqual(self.writes.value, 0)
        invalid_setup = Bytes8.from_buffer_copy(setup)
        invalid_setup[2] = 1
        self.assertEqual(commit(invalid_setup, payload, 8, 1), 0)
        self.assertEqual(commit(setup, None, 8, 1), 0)
        self.assertEqual(self.writes.value, 0)
        self.assertEqual(commit(setup, payload, 8, 1), 1)
        self.assertEqual(self.writes.value, 1)
        self.assertEqual(self.get_wire(), (1, bytes(payload)))
        runtime_get = self.lib.test_runtime_get
        runtime_get.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
        runtime_get.restype = ctypes.c_uint8
        readback = Bytes8(*([0xEE] * 8))
        self.assertEqual(runtime_get(readback, 7), 0)
        self.assertEqual(bytes(readback), b"\xEE" * 8)
        self.assertEqual(runtime_get(readback, 8), 1)
        self.assertEqual(bytes(readback), bytes(payload))
        step = self.lib.test_step
        step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
        step.restype = ctypes.c_uint16
        self.assertEqual(step(1, 1), 0x207F)

    def test_ep0_get_only_prepares_valid_feature_report(self):
        get = self.lib.test_ep0_prepare_get
        get.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                        ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
        get.restype = ctypes.c_uint8
        setup = Bytes8(0xA1, 1, 0, 3, 1, 0, 8, 0)
        set_setup = Bytes8(0x21, 9, 0, 3, 1, 0, 8, 0)
        payload = Bytes8(0x74, 1, 3, 25, 15, 0, 244, 1)
        self.assertEqual(self.lib.test_restore(), 1)
        self.assertEqual(self.lib.test_save(payload), 1)
        output = Bytes8(*([0xEE] * 8))
        self.assertEqual(get(setup, output, 7), 0)
        self.assertEqual(bytes(output), b"\xEE" * 8)
        self.assertEqual(get(set_setup, output, 8), 0)
        self.assertEqual(bytes(output), b"\xEE" * 8)
        self.assertEqual(get(setup, None, 8), 0)
        self.assertEqual(get(setup, output, 8), 1)
        self.assertEqual(bytes(output), bytes(payload))

    def test_ep0_get_read_failure_does_not_return_cached_settings(self):
        get = self.lib.test_ep0_prepare_get
        get.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                        ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8]
        get.restype = ctypes.c_uint8
        setup = Bytes8(0xA1, 1, 0, 3, 1, 0, 8, 0)
        saved = Bytes8(0x74, 1, 3, 25, 15, 0, 244, 1)
        self.assertEqual(self.lib.test_restore(), 1)
        self.assertEqual(self.lib.test_save(saved), 1)
        output = Bytes8(*([0xEE] * 8))
        self.read_fail.value = 1
        self.assertEqual(get(setup, output, 8), 0)
        self.assertEqual(bytes(output), b"\xEE" * 8)
        self.read_fail.value = 255
        self.assertEqual(get(setup, output, 8), 1)
        self.assertEqual(bytes(output), bytes(saved))

    def test_failed_ep0_save_preserves_active_motion_settings(self):
        commit = self.lib.test_ep0_commit
        commit.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                           ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8, ctypes.c_uint8]
        commit.restype = ctypes.c_uint8
        step = self.lib.test_step
        step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
        step.restype = ctypes.c_uint16
        setup = Bytes8(0x21, 9, 0, 3, 1, 0, 8, 0)
        requested = Bytes8(0x74, 1, 3, 0, 20, 0, 232, 3)

        self.assertEqual(self.lib.test_restore(), 1)
        original = Bytes8(0x74, 1, 0, 0, 0, 0, 232, 3)
        self.assertEqual(commit(setup, original, 8, 1), 1)
        self.failure.value = 0
        self.assertEqual(commit(setup, requested, 8, 1), 0)
        self.assertEqual(step(1, 1), 128)
        self.assertEqual(self.writes.value, 2)
        self.assertEqual(self.get_wire(), (1, bytes((0x74, 1, 0, 0, 0, 0, 232, 3))))

    def test_ep0_can_retry_first_save_after_interrupted_write_and_restart(self):
        commit = self.lib.test_ep0_commit
        commit.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                           ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8, ctypes.c_uint8]
        commit.restype = ctypes.c_uint8
        setup = Bytes8(0x21, 9, 0, 3, 1, 0, 8, 0)
        changed = Bytes8(0x74, 1, 2, 34, 55, 0, 32, 3)
        for cut in range(8):
            with self.subTest(cut=cut):
                self.lib.fake_reset()
                self.assertEqual(self.lib.test_restore(), 1)
                self.failure.value = cut
                self.assertEqual(commit(setup, changed, 8, 1), 0)
                self.assertEqual(self.lib.test_restore(), 1)
                self.assertEqual(self.get_wire(), (1, bytes((0x74, 1, 0, 0, 0, 0, 232, 3))))
                self.failure.value = 255
                self.assertEqual(commit(setup, changed, 8, 1), 1)
                self.assertEqual(self.lib.test_restore(), 1)
                self.assertEqual(self.get_wire(), (1, bytes(changed)))

    def test_ep0_readback_fault_requires_reconciliation_on_next_restore(self):
        commit = self.lib.test_ep0_commit
        commit.argtypes = [ctypes.POINTER(ctypes.c_uint8),
                           ctypes.POINTER(ctypes.c_uint8), ctypes.c_uint8, ctypes.c_uint8]
        commit.restype = ctypes.c_uint8
        step = self.lib.test_step
        step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
        step.restype = ctypes.c_uint16
        setup = Bytes8(0x21, 9, 0, 3, 1, 0, 8, 0)
        changed = Bytes8(0x74, 1, 3, 0, 20, 0, 232, 3)

        self.assertEqual(self.lib.test_restore(), 1)
        self.readback_corrupt.value = 1
        self.assertEqual(commit(setup, changed, 8, 1), 0)
        # The write may commit even when the follow-up transport read fails.
        # Until a restore, active motion still uses the earlier defaults.
        self.assertEqual(step(1, 1), 128)
        self.readback_corrupt.value = 0
        self.assertEqual(self.get_wire(), (1, bytes(changed)))
        self.assertEqual(self.lib.test_restore(), 1)
        self.assertEqual(step(1, 1), 0x207F)

    def test_ep0_hook_preserves_other_report_routes(self):
        """The proposed hook must leave OEM Input, Output and vendor IDs alone."""
        route = self.lib.tt_ep0_route
        route.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
        route.restype = ctypes.c_uint8
        for request_type, request in ((0xA1, 1), (0x21, 9)):
            for report_type in (1, 2, 3):
                for report_id in (0, 1, 0xEF, 0xF4, 0xF5, 0xF8):
                    for interface in (0, 1, 2):
                        for length in (0, 1, 7, 8, 9, 64):
                            packet = Bytes8(request_type, request, report_id,
                                            report_type, interface, 0, length, 0)
                            expected = (1 if request_type == 0xA1 else 2) if (
                                report_type == 3 and report_id == 0 and
                                interface == 1 and length == 8
                            ) else 0
                            self.assertEqual(route(packet), expected)
        self.assertEqual(self.writes.value, 0)

    def test_saved_feature_settings_drive_motion_and_restore(self):
        step = self.lib.test_step
        step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
        step.restype = ctypes.c_uint16
        save = self.lib.test_save
        save.argtypes = [ctypes.POINTER(ctypes.c_uint8)]

        self.assertEqual(self.lib.test_restore(), 1)
        # Analog half sensitivity: two input counts produce one axis step.
        self.assertEqual(save(Bytes8(0x74, 1, 0, 0, 0, 0, 244, 1)), 1)
        self.assertEqual(step(1, 0), 127)
        self.assertEqual(step(1, 0), 128)

        # Digital, reversed, deadzone one count, five ms hold.
        wire = Bytes8(0x74, 1, 3, 1, 5, 0, 232, 3)
        self.assertEqual(save(wire), 1)
        self.assertEqual(self.get_wire(), (1, bytes(wire)))
        self.assertEqual(self.lib.test_restore(), 1)
        self.assertEqual(step(1, 0), 127)
        self.assertEqual(step(1, 0), 0x207f)
        self.assertEqual(step(0, 4), 0x207f)

        # An interrupted save must leave the current motion state active.
        self.failure.value = 0
        self.assertEqual(save(Bytes8(0x74, 1, 0, 0, 0, 0, 232, 3)), 0)
        self.assertEqual(step(0, 1), 127)
        self.assertEqual(self.get_wire(), (1, bytes(wire)))

    def test_all_four_wire_modes_change_live_turntable_output(self):
        step = self.lib.test_step
        step.argtypes = [ctypes.c_int8, ctypes.c_uint16]
        step.restype = ctypes.c_uint16
        save = self.lib.test_save
        save.argtypes = [ctypes.POINTER(ctypes.c_uint8)]
        save.restype = ctypes.c_uint8
        expected = (128, 126, 0x107F, 0x207F)
        for flags, output in enumerate(expected):
            self.lib.fake_reset()
            self.assertEqual(self.lib.test_restore(), 1)
            payload = Bytes8(0x74, 1, flags, 0, 20, 0, 232, 3)
            self.assertEqual(save(payload), 1)
            self.assertEqual(step(1, 0), output)
            self.assertEqual(self.get_wire(), (1, bytes(payload)))
            self.assertEqual(self.lib.test_restore(), 1)
            self.assertEqual(step(1, 0), output)

    def test_save_and_readback_all_four_settings(self):
        wire = bytes((0x74, 1, 2, 50, 255, 0, 232, 3))
        self.assertEqual(self.set_wire(wire), 1)
        self.assertEqual(self.get_wire(), (1, wire))
        updated = bytes((0x74, 1, 0, 0, 0, 0, 100, 0))
        self.assertEqual(self.set_wire(updated), 1)
        self.assertEqual(self.get_wire(), (1, updated))

    def test_reverse_round_trip_and_old_record_compatibility(self):
        for flags in (0, 1, 2, 3):
            wire = bytes((0x74, 1, flags, 25, 10, 0, 244, 1))
            self.assertEqual(self.set_wire(wire), 1)
            self.assertEqual(self.get_wire(), (1, wire))

    def test_existing_four_setting_record_restores_with_reverse_off(self):
        from tt_codec import TTSettings, encode
        # The existing format uses byte 6 as the digital value, 0 or 1.
        for digital in (False, True):
            self.lib.fake_reset()
            record = encode(TTSettings(5, 25, 10, digital), sequence=42)
            self.eeprom[:8] = record
            expected_flags = 2 if digital else 0
            expected = bytes((0x74, 1, expected_flags, 25, 10, 0, 244, 1))
            self.assertEqual(self.get_wire(), (1, expected))
            self.assertEqual(self.writes.value, 0)

    def test_repeated_saves_and_reconnect_reads_preserve_all_gain_modes(self):
        gains = ((100, 0), (200, 0), (44, 1), (144, 1), (244, 1),
                 (88, 2), (188, 2), (32, 3), (132, 3), (232, 3))
        for index, (low, high) in enumerate(gains):
            for digital in (0, 1):
                wire = bytes((0x74, 1, digital << 1,
                              50 if digital else 0, 255 - index,
                              0, low, high))
                self.assertEqual(self.set_wire(wire), 1)
                # A fresh Feature GET reconstructs the settings from slots.
                self.assertEqual(self.get_wire(), (1, wire))
        self.assertEqual(self.writes.value, 20)

    def test_journal_sequence_wrap_after_256_saves(self):
        gains = ((100, 0), (200, 0), (44, 1), (144, 1), (244, 1),
                 (88, 2), (188, 2), (32, 3), (132, 3), (232, 3))
        for number in range(260):
            low, high = gains[number % len(gains)]
            payload = bytes((0x74, 1, (number & 1) << 1,
                             number % 51, number & 255, 0, low, high))
            self.assertEqual(self.set_wire(payload), 1)
            self.assertEqual(self.get_wire(), (1, payload))
        # The mock write counter is uint8_t and wraps independently of the journal.
        self.assertEqual(self.writes.value, 260 & 255)

    def test_blank_storage_reports_defaults_without_implicit_write(self):
        self.assertEqual(self.get_wire(), (1, bytes((0x74, 1, 0, 0, 0, 0, 232, 3))))
        self.assertEqual(self.writes.value, 0)

    def test_incorrect_length_or_report_id_is_rejected(self):
        wire = bytes((0x74, 1, 0, 0, 0, 0, 100, 0))
        self.assertEqual(self.set_wire(wire, 7), 0)
        self.assertEqual(self.set_wire(wire, 9), 0)
        self.assertEqual(self.set_wire(bytes((1,)) + wire, 9), 0)
        self.assertEqual(self.get_wire(7), (0, bytes([0xEE] * 8)))
        self.assertEqual(self.writes.value, 0)

    def test_beef_native_versioned_packet_is_not_interpreted_as_ss001(self):
        # Current Beef Config report places TT fields at 3, 30, 34 and 85.
        # This versioned packet must go through an explicit PC-side adapter.
        native = bytearray(138)
        native[0] = 30
        native[3] = 50
        native[30] = 10
        native[34] = 255
        native[85] = 1
        self.assertEqual(self.set_wire(native, len(native)), 0)
        self.assertEqual(self.writes.value, 0)

    def test_invalid_payload_cannot_overwrite_last_saved_value(self):
        good = bytes((0x74, 1, 2, 25, 10, 0, 244, 1))  # gain 500
        self.assertEqual(self.set_wire(good), 1)
        for index, invalid in ((0, 0x00), (1, 0x02), (3, 51), (5, 1)):
            packet = bytearray(good)
            packet[index] = invalid
            self.assertEqual(self.set_wire(packet), 0)
        self.assertEqual(self.get_wire(), (1, good))
        self.assertEqual(self.writes.value, 1)

    def test_every_unrecognized_gain_is_rejected_without_eeprom_write(self):
        saved = bytes((0x74, 1, 2, 25, 10, 0, 244, 1))
        gains = {(100, 0), (200, 0), (44, 1), (144, 1), (244, 1),
                 (88, 2), (188, 2), (32, 3), (132, 3), (232, 3)}
        self.assertEqual(self.set_wire(saved), 1)
        before = bytes(self.eeprom)
        for high in range(4):
            for low in range(256):
                if (low, high) in gains:
                    continue
                invalid = bytearray(saved)
                invalid[6] = low
                invalid[7] = high
                self.assertEqual(self.set_wire(invalid), 0)
        self.assertEqual(bytes(self.eeprom), before)
        self.assertEqual(self.get_wire(), (1, saved))

    def test_every_invalid_deadzone_and_mode_is_rejected_without_write(self):
        saved = bytes((0x74, 1, 2, 25, 10, 0, 244, 1))
        self.assertEqual(self.set_wire(saved), 1)
        before = bytes(self.eeprom)
        for deadzone in range(51, 256):
            invalid = bytearray(saved)
            invalid[3] = deadzone
            self.assertEqual(self.set_wire(invalid), 0)
        for mode in range(256):
            if mode in (0, 1, 2, 3):
                continue
            invalid = bytearray(saved)
            invalid[2] = mode
            self.assertEqual(self.set_wire(invalid), 0)
        self.assertEqual(bytes(self.eeprom), before)
        self.assertEqual(self.get_wire(), (1, saved))

    def test_partial_write_restores_previous_value(self):
        first = bytes((0x74, 1, 0, 0, 0, 0, 100, 0))
        second = bytes((0x74, 1, 2, 50, 200, 0, 232, 3))
        self.assertEqual(self.set_wire(first), 1)
        for cut in range(8):
            self.failure.value = cut
            self.assertEqual(self.set_wire(second), 0)
            self.assertEqual(self.get_wire(), (1, first))
        self.failure.value = 255
        self.assertEqual(self.set_wire(second), 1)
        self.assertEqual(self.get_wire(), (1, second))

    def test_corrupt_readback_fails_save(self):
        wire = bytes((0x74, 1, 0, 0, 0, 0, 100, 0))
        self.readback_corrupt.value = 1
        self.assertEqual(self.set_wire(wire), 0)

    def test_invalid_or_unreadable_eeprom_never_returns_stale_wire_data(self):
        # A malformed nonblank journal cannot be represented as a valid GET.
        self.eeprom[3] = 51
        self.assertEqual(self.get_wire(), (0, bytes([0xEE] * 8)))
        self.lib.fake_reset()
        self.read_fail.value = 1
        self.assertEqual(self.get_wire(), (0, bytes([0xEE] * 8)))
        self.assertEqual(self.writes.value, 0)


if __name__ == "__main__":
    unittest.main()
