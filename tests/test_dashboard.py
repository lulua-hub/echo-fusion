import unittest
from ingest import ingest
from ledger import Ledger
from server import demo


class Dashboard(unittest.TestCase):
    def setUp(self):
        self.db = Ledger(ingest(demo())[0])

    def test_daily(self):
        r = self.db.dashboard({})
        self.assertEqual([len(s) for s in r["daily"]], [30, 31])
        for series, side in zip(r["daily"], ["current", "previous"]):
            self.assertEqual(sum(d["net"] for d in series), r[side]["net"])

    def test_refund_drill(self):
        alert = self.db.dashboard({"dim": 1})["alert"]
        self.assertEqual(alert["change"], 89100)
        result = self.db.dashboard({"key": alert["key"], "dim": 4, "refundOnly": True})
        self.assertEqual(result["total"], 10)
        self.assertTrue(
            all(r["day"].startswith("2026-04") and r["refund"] for r in result["rows"])
        )
        self.assertIsNone(self.db.dashboard({"platform": "淘宝"})["alert"])

    def test_filter(self):
        r = self.db.dashboard({"search": "棉质"})
        self.assertEqual(r["total"], 2)
        self.assertEqual(r["current"]["net"], 789000)
