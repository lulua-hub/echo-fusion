import unittest
from unittest.mock import patch

from trends6 import Ask, ask, query


class Times(unittest.TestCase):
    def q(self, t, prior=""):
        return ask(Ask(text=t, previous=prior, mode="fast"))

    def test_edges(self):
        for t in [
            "2011年12月销售额",
            "2009年11月销售额",
            "2011年15月销售额",
            "删除2011年3月订单数",
            "2010年3月至2010年1月销量",
            "2011年1月利润",
        ]:
            self.assertIn("error", self.q(t))

    def test_early(self):
        self.assertEqual(self.q("2009年12月销售额")["series"][0][2:], [None, None])

    def test_year(self):
        self.assertEqual(len(self.q("2010年英国净销售额趋势")["series"]), 12)

    def test_cross(self):
        self.assertEqual(len(self.q("2010年11月至2011年2月销量")["series"]), 4)

    def test_follow(self):
        d = self.q("换成法国呢", "2011年6月德国销售额")
        self.assertEqual(
            (d["market"], d["metric"], d["a"]), ("France", "销售额", "2011-06")
        )

    def test_breakdown(self):
        for t in [
            "2011年3月德国销量环比，拆解商品贡献",
            "2011年4月全球净销售额同比，拆解国家贡献",
        ]:
            self.assertEqual(len(self.q(t)["breakdown"]), 10)

    def test_gate(self):
        with patch("brain.infer", side_effect=[("2", 0.1), ("4", 0.1)]) as f:
            d = ask(Ask(text="2011年6月全球销售额同比下钻"))
            self.assertIn("已查到", f.call_args_list[1].args[1])
            self.assertEqual(d["tool"], "国家")

    def test_rollup(self):
        self.assertEqual(query("select count(*) from detail", [])[0][0], 1038819)
        self.assertEqual(
            query("select sum(invoices) from monthly", [])[0][0],
            query("select count(distinct inv) from detail where cancel=0", [])[0][0],
        )
