import tempfile
import unittest
from pathlib import Path

from oem_inplace_patch import apply_inplace
from rom_gate import APP_END, EXPECTED_SHA256, STOCK, parse_hex


class InplacePatchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.output = Path(self.temp.name) / "candidate.hex"
        self.original = parse_hex(STOCK)
        self.address = min(a for a in self.original if a < APP_END)
        self.before = self.original[self.address]

    def manifest(self, address=None, expected=None, replacement=None):
        return {"format": "ss001-oem-inplace-v1", "stock_sha256": EXPECTED_SHA256,
                "patches": [{"address": self.address if address is None else address,
                             "expected": f"{self.before:02X}" if expected is None else expected,
                             "replacement": f"{self.before ^ 1:02X}" if replacement is None else replacement}]}

    def test_exact_single_byte_diff(self):
        result = apply_inplace(self.manifest(), self.output)
        self.assertTrue(result["pass"])
        self.assertEqual(result["changed_bytes"], 1)
        self.assertEqual(set(parse_hex(self.output)), set(self.original))
        stock_lines = STOCK.read_bytes().splitlines(keepends=True)
        output_lines = self.output.read_bytes().splitlines(keepends=True)
        self.assertEqual(len(stock_lines), len(output_lines))
        self.assertEqual(len(STOCK.read_bytes()), len(self.output.read_bytes()))
        for original, updated in zip(stock_lines, output_lines):
            self.assertEqual(original[:9], updated[:9])
            self.assertEqual(original[len(original.rstrip(b"\r\n")):],
                             updated[len(updated.rstrip(b"\r\n")):])

    def test_bad_manifest_preserves_existing_output(self):
        self.output.write_bytes(b"previous-result")
        with self.assertRaises(ValueError):
            apply_inplace(self.manifest(expected="00" if self.before != 0 else "01"), self.output)
        self.assertEqual(self.output.read_bytes(), b"previous-result")

    def test_reject_original_mismatch(self):
        with self.assertRaises(ValueError):
            apply_inplace(self.manifest(expected=f"{self.before ^ 1:02X}"), self.output)

    def test_reject_protected_or_unrecorded(self):
        with self.assertRaises(ValueError):
            apply_inplace(self.manifest(address=APP_END), self.output)
        with self.assertRaises(ValueError):
            apply_inplace(self.manifest(address=0x3F3F), self.output)

    def test_reject_length_and_overlap(self):
        with self.assertRaises(ValueError):
            apply_inplace(self.manifest(replacement="0102"), self.output)
        conflict = self.manifest()
        conflict["patches"].append(dict(conflict["patches"][0]))
        with self.assertRaises(ValueError):
            apply_inplace(conflict, self.output)

    def test_reject_wrong_stock(self):
        patch = self.manifest()
        patch["stock_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            apply_inplace(patch, self.output)

    def test_stock_source_cannot_be_overwritten(self):
        original = STOCK.read_bytes()
        with self.assertRaisesRegex(ValueError, "immutable OEM stock"):
            apply_inplace(self.manifest(), STOCK)
        self.assertEqual(STOCK.read_bytes(), original)

    def test_malformed_manifest_fails_without_touching_previous_output(self):
        self.output.write_bytes(b"existing")
        for entry in ({"address": True, "expected": "00", "replacement": "01"},
                      {"address": "0", "expected": "00", "replacement": "01"},
                      {"address": self.address, "expected": None, "replacement": "01"},
                      {"address": self.address, "expected": "00"},
                      None):
            manifest = self.manifest()
            manifest["patches"] = [entry]
            with self.subTest(entry=entry):
                with self.assertRaises(ValueError):
                    apply_inplace(manifest, self.output)
                self.assertEqual(self.output.read_bytes(), b"existing")


if __name__ == "__main__":
    unittest.main()
