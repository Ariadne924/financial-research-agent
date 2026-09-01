import unittest

from web.subsidiary_profit import load_subsidiary_profit, subsidiary_treemap_nodes


class SubsidiaryProfitTest(unittest.TestCase):
    def test_contract_does_not_treat_sum_as_parent_attributable_profit(self):
        view = load_subsidiary_profit()
        self.assertEqual(view.schema_version, 1)
        self.assertGreater(len(view.rows), 5)
        self.assertEqual(view.reconciliation_status, "not_reconcilable")
        self.assertIsNone(view.group_unallocated_subsidy_10000)
        self.assertTrue(any(row.net_profit_10000 is None for row in view.rows))

    def test_control_nature_comes_from_evidence_not_name_guessing(self):
        view = load_subsidiary_profit()
        self.assertEqual(view.listed_company_nature, "民营控股上市公司")
        self.assertTrue(all(row.nature_basis for row in view.rows))

    def test_treemap_area_uses_profit_magnitude_and_color_keeps_profit_direction(self):
        nodes = subsidiary_treemap_nodes(load_subsidiary_profit())
        by_name = {node.name: node for node in nodes}

        self.assertNotIn("云南东润进出口", by_name)
        self.assertEqual(by_name["云南鑫耀半导体材料"].area_10000, 2650.5)
        self.assertEqual(by_name["云南鑫耀半导体材料"].direction, "profit")
        self.assertEqual(by_name["云南东昌金属加工"].area_10000, 2346.1)
        self.assertEqual(by_name["云南东昌金属加工"].net_profit_10000, -2346.1)
        self.assertEqual(by_name["云南东昌金属加工"].direction, "loss")
        self.assertTrue(all(node.area_10000 > 0 for node in nodes))


if __name__ == "__main__":
    unittest.main()
