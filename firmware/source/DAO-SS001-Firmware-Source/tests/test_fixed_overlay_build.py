import tempfile
import unittest
from pathlib import Path

from build_offline_overlay import build
from rom_gate import STOCK, audit, parse_hex


class FixedOverlayBuildTests(unittest.TestCase):
    def test_fixed_settings_are_linked_into_distinct_rom_images(self):
        with tempfile.TemporaryDirectory(prefix="ss001-fixed-overlay-") as temporary:
            folder = Path(temporary)
            dynamic = folder / "dynamic.hex"
            analog = folder / "fixed-analog.hex"
            digital = folder / "fixed-digital.hex"

            build(dynamic)
            self.assertIsNone(build(analog, fixed_config=(5, 12, 30, 0)))
            build(digital, fixed_config=(5, 12, 30, 3), fixed_output_only=True)

            dynamic_image = parse_hex(dynamic)
            analog_image = parse_hex(analog)
            digital_image = parse_hex(digital)
            self.assertLess(len(analog_image), len(dynamic_image))
            self.assertLess(len(digital_image), len(analog_image))
            self.assertLessEqual(len(analog_image) - len(parse_hex(STOCK)), 650)
            self.assertLessEqual(len(digital_image) - len(parse_hex(STOCK)), 400)
            self.assertNotEqual(analog_image, digital_image)
            self.assertTrue(audit(analog)["pass"])
            self.assertTrue(audit(digital)["pass"])
            self.assertTrue(audit(STOCK)["stock_identical"])


if __name__ == "__main__":
    unittest.main()
