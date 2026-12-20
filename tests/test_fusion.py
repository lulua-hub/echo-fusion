import unittest, os, sqlite3
from unittest.mock import patch
from server import demo
from ledger import Ledger
from planner import run
from ingest import ingest


class Fusion(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = Ledger(ingest(demo())[0])

    def ask(self, q, **params):
        return run(self.db, dict(q=q, fast=True, **params))

    def test_sql(self):
        r = self.ask("抖音棉质短袖贡献余额")
        self.assertEqual(r["values"][1], (99 - 40 - 5) * 30 * 100 - 99000)
        self.assertEqual(r["queries"][1]["sql"].count("JOIN"), 2)
        self.assertNotIn("棉质短袖", r["queries"][1]["sql"])

    def test_readonly(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.db.conn.execute("DELETE FROM orders")

    def test_stop(self):
        r = self.ask("2025年4月实付同比")
        self.assertEqual(len(r["queries"]), 1)
        self.assertIsNone(r["values"][0])

    def test_rates(self):
        self.assertAlmostEqual(self.ask("退款占比")["values"][1], 99000 / 8880)

    def test_avg(self):
        self.assertEqual(self.ask("淘宝单均实付")["values"][1], 7400)

    def test_turns(self):
        r = self.ask("抖音棉质短袖退款额")
        self.assertEqual(self.ask("换成淘宝呢", **r["scope"])["values"], [0, 0])

    def test_reject(self):
        for q in [
            "京东销量",
            "2027年4月净收",
            "明年预测",
            "删除订单",
            "广告费用",
            "「根本没有」实付",
        ]:
            with self.assertRaises(ValueError):
                self.ask(q)

    def test_profit(self):
        self.assertEqual(self.ask("为什么赚的钱少了")["focus"], "margin")

    @patch.dict(os.environ, ECHO_MODEL="test")
    @patch("planner.choose", return_value=2)
    def test_live(self, choice):
        r = run(self.db, dict(q="到手的钱为什么少了"))
        self.assertEqual(r["focus"], "net")
        self.assertEqual(r["dim"], 4)
        self.assertIn("'refund': 89100", choice.call_args.args[0])
        self.assertEqual(
            [a["tool"] for a in r["queries"]], ["total", "groups", "reasons"]
        )

    def test_tampering(self):
        valid = self.db.dashboard

        def fake(p):
            r = valid(p)
            return dict(r, current=dict(r["current"], net=777))

        with patch.object(self.db, "dashboard", fake):
            with self.assertRaises(ValueError):
                self.ask("各平台净收")
