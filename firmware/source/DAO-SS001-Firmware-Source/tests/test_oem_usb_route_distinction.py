"""Guard differences between stock Output and vendor Feature receive paths."""

import unittest

from audit_oem_output_receive import audit as audit_output
from audit_oem_ep0_emulation import audit as audit_feature


class OEMUSBRouteDistinctionTests(unittest.TestCase):
    def test_output_set_and_feature_set_use_distinct_fixed_reads(self):
        output = audit_output()
        feature = audit_feature()
        self.assertEqual(output["mode_0_reads_with_ten_byte_fifo"], 10)
        self.assertEqual(output["mode_1_reads_with_twenty_byte_fifo"], 20)
        self.assertEqual(feature["stock_set_report_out_reads"],
                         {"stock_mode_0": 10, "stock_mode_1": 18})
        self.assertFalse(output["setup_length_filtered"])
        self.assertFalse(feature["real_usb_rx_length_ready_fifo_proven"])
        self.assertFalse(feature["synthetic_stock_set_feature_id_one_accepted"])
