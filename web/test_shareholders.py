import unittest

from config import settings
from web.evidence import EvidenceStore
from web.shareholders import (
    Holder,
    classify_holder,
    diff_snapshots,
    load_shareholder_series,
    normalize_holder_name,
    pledge_exposure,
    shareholder_claims,
    snapshot_evidence,
)


class ShareholderTests(unittest.TestCase):
    def test_normalizes_line_breaks_but_does_not_merge_distinct_institutions(self):
        self.assertEqual(normalize_holder_name("香港中央结算有限\n公司"), "香港中央结算有限公司")
        self.assertNotEqual(
            normalize_holder_name("UBS AG"), normalize_holder_name("高盛国际－自有资金")
        )

    def test_classification_requires_disclosed_basis(self):
        state = Holder("核工业队", 1, 0.1, "state_owned", "报告标注国有法人")
        unknown = Holder("某某国资投资", 1, 0.1, "unconfirmed", "仅名称，未披露性质")
        northbound = Holder("香港中央结算有限公司", 1, 0.1, "northbound_proxy", "名义持有人")
        self.assertEqual(classify_holder(state), "state_owned")
        self.assertEqual(classify_holder(unknown), "unconfirmed")
        self.assertEqual(classify_holder(northbound), "northbound_proxy")

    def test_diff_marks_top_ten_exit_as_unknown_not_disposal(self):
        snapshots = load_shareholder_series(settings.DATA_DIR / "shareholders.v1.json")
        changes = diff_snapshots(snapshots[1], snapshots[2])
        exited = next(
            item for item in changes if item.name == "MORGAN STANLEY & CO.INTERNATIONAL PLC."
        )
        self.assertEqual(exited.status, "out_of_top_ten_unknown")
        self.assertIsNone(exited.ending_shares)

    def test_northbound_and_pledge_metrics_use_disclosed_denominators(self):
        snapshots = load_shareholder_series(settings.DATA_DIR / "shareholders.v1.json")
        latest = snapshots[-1]
        northbound = next(item for item in latest.holders if item.category == "northbound_proxy")
        exposure = pledge_exposure(latest)
        self.assertEqual(northbound.shares, 16_981_912)
        self.assertAlmostEqual(exposure["controlling_holder_pledged_pct"], 37.4, places=1)
        self.assertEqual(exposure["risk_level"], "medium")
        self.assertEqual(exposure["probability"], "not_estimated")
        claims = shareholder_claims(latest)
        evidence = snapshot_evidence(latest)
        self.assertTrue(all(evidence.id in claim.evidence_ids for claim in claims))
        self.assertEqual(EvidenceStore(settings.DATA_DIR).resolve(evidence).precision, "page")


if __name__ == "__main__":
    unittest.main()
