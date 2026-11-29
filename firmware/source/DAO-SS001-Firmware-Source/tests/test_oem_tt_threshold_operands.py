import unittest

from audit_oem_tt_threshold_operands import inspect


class TTThresholdAuditTests(unittest.TestCase):
    def test_historical_operands_still_match_oem(self):
        entries = inspect()["findings"]
        self.assertEqual([x["operand_address"] for x in entries], ["0x19FC", "0x1A9B"])
        self.assertTrue(all(x["original_bytes"] == "76 02" for x in entries))
        self.assertTrue(all(not x["threshold_semantics_verified"] for x in entries))

    def test_both_conditional_writes_target_same_iram(self):
        first, second = [x["conditional_write"] for x in inspect()["findings"]]
        self.assertEqual(first["destination_iram"], second["destination_iram"])
        self.assertEqual(first["branch_bit"], "0x30")
        self.assertEqual((first["bit_set_stores"], first["bit_clear_stores"]), (1, 2))
        self.assertEqual((second["bit_set_stores"], second["bit_clear_stores"]), (2, 1))

    def test_cross_references_are_only_unverified_candidates(self):
        xrefs = inspect()["candidate_cross_references"]
        self.assertFalse(xrefs["disassembly_verified"])
        self.assertFalse(xrefs["control_flow_verified"])
        self.assertEqual(xrefs["possible_direct_calls_or_jumps"],
                         {"0x19F2": [], "0x1A95": []})
        accesses = {entry["address"]: entry["opcode"]
                    for entry in xrefs["possible_bit_0x30_accesses"]}
        self.assertEqual(accesses["0x19F4"], "JNB")
        self.assertEqual(accesses["0x1A97"], "JNB")


if __name__ == "__main__":
    unittest.main()
