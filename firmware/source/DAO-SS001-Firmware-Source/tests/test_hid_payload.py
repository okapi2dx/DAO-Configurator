"""Host-only checks against the legacy SS001-specific TypeScript codec.

The active Beef Board Configurator uses a different native Config schema.
USB interrupt ownership, descriptor installation and physical EEPROM remain gated.
"""
import ctypes
import json
from pathlib import Path
import random
import shutil
import subprocess
import tempfile
import unittest

from test_persist import FAKE_SLOT_IO


class TTSettings(ctypes.Structure):
    _fields_ = [
        ("sensitivity", ctypes.c_uint8),
        ("deadzone", ctypes.c_uint8),
        ("hold_ms", ctypes.c_uint8),
        ("digital", ctypes.c_uint8),
    ]


Bytes8 = ctypes.c_uint8 * 8


class HidPayloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        gcc = shutil.which("gcc")
        if not gcc:
            raise unittest.SkipTest("gcc unavailable")
        cls.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        root = Path(__file__).resolve().parents[1]
        adapter = Path(cls.tmp.name) / "slot_io.c"
        adapter.write_text(FAKE_SLOT_IO, encoding="ascii")
        output = Path(cls.tmp.name) / "tt_hid.dll"
        subprocess.run([
            gcc, "-shared", "-O2", "-I", str(root / "firmware"), "-o", str(output),
            str(adapter),
            *(str(root / "firmware" / name) for name in (
                "tt_codec.c", "tt_journal.c", "tt_persist.c", "tt_hid_payload.c",
            )),
        ], check=True, capture_output=True, text=True)
        cls.lib = ctypes.CDLL(str(output))
        cls.lib.tt_hid_decode.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.POINTER(TTSettings)]
        cls.lib.tt_hid_decode.restype = ctypes.c_uint8
        cls.lib.tt_hid_encode.argtypes = [ctypes.POINTER(TTSettings), ctypes.POINTER(ctypes.c_uint8)]
        cls.lib.tt_hid_encode.restype = ctypes.c_uint8
        cls.lib.tt_persist_save.argtypes = [ctypes.POINTER(TTSettings)]
        cls.lib.tt_persist_save.restype = ctypes.c_uint8
        cls.lib.tt_persist_load.argtypes = [ctypes.POINTER(TTSettings)]
        cls.lib.tt_persist_load.restype = ctypes.c_uint8
        cls.lib.fake_reset.argtypes = []
        cls.lib.fake_reset.restype = None
        cls.app_settings = (
            root.parent / "outputs" / "ss001-firmware" / "beefboard-configurator"
            / "src" / "lib" / "types" / "ss001-turntable-settings.ts"
        )

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def setUp(self):
        self.lib.fake_reset()

    def payload(self, settings):
        output = Bytes8(*([0xEE] * 8))
        self.assertEqual(self.lib.tt_hid_encode(ctypes.byref(settings), output), 1)
        return bytes(output)

    def decode(self, data):
        result = TTSettings(90, 91, 92, 93)
        success = self.lib.tt_hid_decode(Bytes8.from_buffer_copy(data), ctypes.byref(result))
        return success, (result.sensitivity, result.deadzone, result.hold_ms, result.digital)

    def test_known_configurator_feature_vectors(self):
        cases = [
            (TTSettings(1, 0, 0, 0), bytes((0x74, 1, 0, 0, 0, 0, 100, 0))),
            (TTSettings(10, 50, 255, 1), bytes((0x74, 1, 2, 50, 255, 0, 232, 3))),
        ]
        for settings, wire in cases:
            with self.subTest(wire=wire.hex()):
                self.assertEqual(self.payload(settings), wire)
                self.assertEqual(self.decode(wire), (
                    1, (settings.sensitivity, settings.deadzone, settings.hold_ms, settings.digital)
                ))

    def test_active_configurator_typescript_matches_firmware(self):
        """Compare the current Configurator's encoder to the C firmware ABI."""
        node = shutil.which("node")
        active_profile = (Path.home() / "Beef-Board-Configurator" / "beef-config"
                          / "src" / "lib" / "types" / "ss001-tt-profile.ts")
        if not node or not active_profile.is_file():
            self.skipTest("active Configurator TypeScript profile or Node unavailable")
        script = (
            f'import {{ encodeSs001TTSettings }} from {json.dumps(active_profile.as_uri())};'
            'const rows = [];'
            'for (let sensitivity = 1; sensitivity <= 10; sensitivity++) {'
            'for (const digital of [false, true]) {'
            'for (const reverse of [false, true]) {'
            'const settings = { sensitivity, deadzone: 50, holdMs: 255, digital, reverse };'
            'rows.push([...encodeSs001TTSettings(settings)]);'
            '}}}'
            'console.log(JSON.stringify(rows));'
        )
        result = subprocess.run(
            [node, "--experimental-strip-types", "--input-type=module", "-e", script],
            capture_output=True, text=True, check=True, timeout=20,
        )
        rows = json.loads(result.stdout)
        self.assertEqual(len(rows), 40)
        for sensitivity in range(1, 11):
            for digital in (0, 1):
                for reverse in (0, 1):
                    with self.subTest(sensitivity=sensitivity, digital=digital, reverse=reverse):
                        settings = TTSettings(sensitivity, 50, 255, digital | (reverse << 1))
                        wire = bytes(rows[(sensitivity - 1) * 4 + digital * 2 + reverse])
                        self.assertEqual(self.payload(settings), wire)
                        self.assertEqual(self.decode(wire),
                                         (1, (sensitivity, 50, 255, digital | (reverse << 1))))

    def test_rejects_unsupported_legacy_controls_and_invalid_fields(self):
        good = bytearray(self.payload(TTSettings(5, 25, 200, 1)))
        altered = {
            "magic": (0, 0x73), "version": (1, 2),
            "reserved_flag": (2, 0x82), "deadzone": (3, 51),
            "delay": (5, 1), "fractional_gain": (6, 0xF9),
            "gain_zero": (6, 0),
        }
        for name, (position, value) in altered.items():
            with self.subTest(name=name):
                wire = bytearray(good)
                wire[position] = value
                self.assertEqual(self.decode(wire), (0, (90, 91, 92, 93)))
        for sensitivity, deadzone, digital in ((0, 0, 0), (11, 0, 0), (5, 51, 0), (5, 0, 4)):
            with self.subTest(settings=(sensitivity, deadzone, digital)):
                output = Bytes8(*([0xEE] * 8))
                self.assertEqual(self.lib.tt_hid_encode(
                    ctypes.byref(TTSettings(sensitivity, deadzone, 0, digital)), output
                ), 0)
                self.assertEqual(bytes(output), b"\xEE" * 8)

    def test_gain_milli_exactly_ten_valid_values(self):
        """All other gains are rejected without modifying the settings."""
        for gain in range(0, 1101):
            wire = bytes((0x74, 1, 0, 5, 25, 0, gain & 0xFF, gain >> 8))
            success, fields = self.decode(wire)
            if gain in range(100, 1001, 100):
                self.assertEqual((success, fields), (1, (gain // 100, 5, 25, 0)))
            else:
                self.assertEqual((success, fields), (0, (90, 91, 92, 93)))

    def test_configurator_to_persist_to_reload_to_configurator(self):
        for sensitivity in (1, 5, 10):
            for digital in (0, 1):
                with self.subTest(sensitivity=sensitivity, digital=digital):
                    self.lib.fake_reset()
                    wire = self.payload(TTSettings(sensitivity, 50, 255, digital))
                    restored = TTSettings()
                    self.assertEqual(
                        self.lib.tt_hid_decode(Bytes8.from_buffer_copy(wire), ctypes.byref(restored)), 1
                    )
                    self.assertEqual(self.lib.tt_persist_save(ctypes.byref(restored)), 1)
                    restored = TTSettings()
                    self.assertEqual(self.lib.tt_persist_load(ctypes.byref(restored)), 1)
                    self.assertEqual(self.payload(restored), wire)

    def test_legacy_ss001_typescript_encoding_parity(self):
        node = shutil.which("node")
        if not node or not self.app_settings.is_file():
            raise unittest.SkipTest("Node or original Configurator TypeScript unavailable")
        rng = random.Random(20261122)
        cases = [(1, 0, 0, 0), (10, 50, 255, 1)]
        cases.extend((rng.randint(1, 10), rng.randint(0, 50),
                      rng.randint(0, 255), rng.randint(0, 1)) for _ in range(64))
        code = f"""
import {{readFileSync}} from 'node:fs';
import {{encodeSs001TurntableSettings, decodeSs001TurntableSettings}} from {json.dumps(self.app_settings.as_uri())};
const samples = JSON.parse(readFileSync(0, 'utf8'));
const result = samples.map(([s, dz, hold, digital]) => {{
  const data = encodeSs001TurntableSettings({{
    reverse:false, digital:!!digital, deadzoneCounts:dz, holdMs:hold, delayMs:0,
    gainMilli:s*100
  }});
  const decoded = decodeSs001TurntableSettings(new DataView(data.buffer));
  if (decoded.gainMilli !== s*100 || decoded.holdMs !== hold || decoded.deadzoneCounts !== dz)
    throw new Error('TypeScript decode mismatch');
  return Buffer.from(data).toString('hex');
}});
process.stdout.write(JSON.stringify(result));
"""
        result = subprocess.run(
            [node, "--experimental-strip-types", "--input-type=module", "-e", code],
            input=json.dumps(cases), capture_output=True, text=True, timeout=20, check=True,
        )
        expected = json.loads(result.stdout)
        self.assertEqual(
            expected,
            [self.payload(TTSettings(*sample)).hex() for sample in cases],
        )

    def test_active_configurator_typescript_encoding_parity(self):
        node = shutil.which("node")
        active_codec = Path(r"C:\Users\mroka\Beef-Board-Configurator\beef-config\src\lib\types\ss001-tt-profile.ts")
        if not node or not active_codec.is_file():
            raise unittest.SkipTest("Active Configurator TypeScript unavailable")
        rng = random.Random(20261122)
        samples = [(1, 0, 0, 0), (10, 50, 255, 1)]
        samples.extend((rng.randint(1, 10), rng.randint(0, 50),
                        rng.randint(0, 255), rng.randint(0, 1)) for _ in range(64))
        code = f"""
import {{readFileSync}} from 'node:fs';
import {{encodeSs001TTSettings, decodeSs001TTSettings}} from {json.dumps(active_codec.as_uri())};
const samples = JSON.parse(readFileSync(0, 'utf8'));
const encoded = samples.map(([sensitivity, deadzone, holdMs, digital]) => {{
  const bytes = encodeSs001TTSettings({{sensitivity, deadzone, holdMs, digital: !!digital}});
  const decoded = decodeSs001TTSettings(new DataView(bytes.buffer));
  if (decoded.sensitivity !== sensitivity || decoded.deadzone !== deadzone ||
      decoded.holdMs !== holdMs || decoded.digital !== !!digital)
    throw new Error('Active TypeScript round-trip mismatch');
  return Buffer.from(bytes).toString('hex');
}});
process.stdout.write(JSON.stringify(encoded));
"""
        result = subprocess.run(
            [node, "--experimental-strip-types", "--input-type=module", "-e", code],
            input=json.dumps(samples), capture_output=True, text=True, timeout=20, check=True,
        )
        self.assertEqual(json.loads(result.stdout),
                         [self.payload(TTSettings(*sample)).hex() for sample in samples])


if __name__ == "__main__":
    unittest.main()
