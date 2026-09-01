"""End-to-end test for the simplified public-equity valuation chain."""

import unittest

from agent.investment_chain import run_yunnan_germanium_example


class InvestmentChainTests(unittest.TestCase):
    def test_yunnan_germanium_chain_is_connected_end_to_end(self) -> None:
        result = run_yunnan_germanium_example()

        self.assertEqual(result["issuer"], "云南锗业")
        self.assertEqual(result["ticker"], "002428")
        self.assertEqual(result["grade"], "screen-grade")
        self.assertEqual(result["dcf"]["status"], "success")
        self.assertTrue(2 <= len(result["dcf"]["self_verification"]) <= 4)
        self.assertTrue(0 <= result["dcf"]["confidence"] <= 1)
        self.assertEqual(len(result["sensitivity"]["matrix"]["rows"]), 5)
        self.assertTrue(result["validation"]["answer"]["passed"])
        self.assertTrue(result["validation"]["reconciliation_checks"])


if __name__ == "__main__":
    unittest.main()
