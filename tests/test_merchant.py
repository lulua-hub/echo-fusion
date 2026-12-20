import base64
import io
import os
import unittest
from datetime import datetime
from unittest.mock import patch

import openpyxl
import xlwt

from diagnosis import report
from ingest import code, day, ingest, money, read
from server import demo, process


def file(data, name="a.csv", kind="订单", **kwargs):
    if isinstance(data, str):
        data = data.encode()
    f = dict(
        data=base64.b64encode(data).decode(),
        name=name,
        kind=kind,
        platform="京东",
        shop="主店",
        unit="元",
    )
    f.update(kwargs)
    f["map"] = read(f)[0]["map"]
    return f


head = "订单号,付款时间,商品名称,实付,已退款金额\n"
one = head + "101,2026-04-01,茶,30,10\n"


class Checks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = ingest(demo())[0]

    def test_sum(self):
        r = report(self.rows, {})
        self.assertEqual(r["current"]["net"], 789000)
        self.assertEqual(r["current"]["margin"], 375000)
        self.assertEqual(r["parts"], dict(paid=-29600, refund=-89100))
        self.assertEqual(r["groups"][0]["reasons"][0], ("尺码偏小", 8))
        self.assertIn("退款占比升高", r["groups"][0]["flags"])

    def test_year(self):
        self.assertEqual(report(self.rows, {"year": True})["parts"]["paid"], 0)

    def test_all(self):
        for k in ["net", "paid", "margin", "refund"]:
            for d in [1, 2, 4]:
                r = report(self.rows, dict(dim=d, metric=k))
                self.assertEqual(
                    sum(t["delta"] for t in r["groups"]),
                    r["current"][k] - r["previous"][k],
                )

    def test_shop(self):
        self.assertEqual(
            report(self.rows, dict(platform="淘宝"))["current"]["refund"], 0
        )

    def test_missing(self):
        r = report(ingest([file("订单号,日期,商品,实付\n1,20260101,X,90")])[0], {})
        self.assertIsNone(r["current"]["net"])
        self.assertFalse(r["parts"])

    def test_duplicate(self):
        f = file(one)
        self.assertEqual(ingest([f, f])[1][1]["duplicates"], 1)
        self.assertEqual(len(ingest([f, dict(f, shop="二店")])[0]), 2)
        with self.assertRaises(ValueError):
            ingest([f, file(one.replace("30", "29"))])

    def test_refund(self):
        f = file(
            "订单号,售后单号,退款金额,退款状态\n101,A,4,成功\n101,B,6,成功\n101,C,5,退款中",
            kind="退款",
        )
        self.assertEqual(ingest([file(one), f, f])[0][0]["refund"], 1000)
        with self.assertRaises(ValueError):
            ingest([file(one.replace("30,10", "30,5")), f])
        with self.assertRaises(ValueError):
            ingest([file(one), dict(f, shop="二店")])

    def test_bad(self):
        for v in ["1.001", "-1", "NaN", "10,0"]:
            with self.assertRaises(ValueError):
                money(v, "元")
        with self.assertRaises(ValueError):
            code(123456789123456789)
        with self.assertRaises(ValueError):
            ingest([file(one.replace("30,10", "3,10"))])
        with self.assertRaises(ValueError):
            day("2025-02-29")

    def test_gbk(self):
        self.assertEqual(ingest([file(one.encode("gbk"), unit="分")])[0][0]["paid"], 30)

    def test_manual(self):
        f = file("甲,乙,丙,丁\nT1,20260601,甲,34")
        f["map"] = dict(id=0, day=1, item=2, paid=3)
        self.assertEqual(ingest([f])[0][0]["paid"], 3400)

    def test_excel(self):
        book = openpyxl.Workbook()
        sheet = book.create_sheet("付款")
        sheet.append(["说明"])
        sheet.append(head.strip().split(","))
        sheet.append(["00123456789012345678", datetime(2026, 4, 1), "茶", 30, 10])
        buf = io.BytesIO()
        book.save(buf)
        f = file(buf.getvalue(), "a.xlsx", sheet=1)
        self.assertEqual(read(f)[0]["header"], 2)
        self.assertEqual(ingest([f])[0][0]["day"], "2026-04-01")
        self.assertEqual(ingest([f])[0][0]["id"], "00123456789012345678")

    def test_legacy(self):
        b = xlwt.Workbook()
        s = b.add_sheet("订单")
        for i, line in enumerate(one.strip().splitlines()):
            for j, v in enumerate(line.split(",")):
                s.write(i, j, v)
        buf = io.BytesIO()
        b.save(buf)
        self.assertEqual(ingest([file(buf.getvalue(), "b.xls")])[0][0]["refund"], 1000)

    def test_trace(self):
        r = report(self.rows, {"key": report(self.rows, {})["groups"][0]["key"]})
        self.assertEqual(r["total"], 61)
        self.assertTrue(r["rows"][0]["ref"].startswith("***"))

    @patch.dict(os.environ, ECHO_MODEL="")
    def test_session(self):
        t = process("demo", {})["token"]
        self.assertEqual(
            process("report", dict(token=t, q="哪个平台净收下降"))["dim"], 1
        )
        process("delete", dict(token=t))
        with self.assertRaises(ValueError):
            process("report", dict(token=t))


class Extra(unittest.TestCase):
    def test_cost_channel(self):
        with self.assertRaises(ValueError):
            ingest([file(one), file("货号,单位成本\nA,23", kind="成本", shop="不存在")])

    def test_multipack(self):
        rows, _, _ = ingest(
            [
                file(
                    "订单号,日期,商品,货号,数量,实付,费用,退款金额\n100,20260101,茶,A,3,50,2,2"
                ),
                file("货号,单位成本\nA,10", kind="成本"),
            ]
        )
        self.assertEqual(report(rows, {})["current"]["margin"], 1600)

    def test_entry_exit(self):
        rows, _, _ = ingest(
            [file(head + "101,2026-04-01,茶,30,10\n102,2026-03-10,牛奶,10,0")]
        )
        self.assertEqual(
            [g["delta"] for g in report(rows, {})["groups"]], [-1000, 2000]
        )

    @patch.dict(os.environ, ECHO_MODEL="test")
    @patch("planner.choose", side_effect=RuntimeError)
    def test_fallback(self, choose):
        r = process("demo", {})
        p = process("report", dict(token=r["token"], q="到手少了"))
        self.assertIn("接管", p["trace"][0])
        self.assertEqual(p["metric"], "net")

    @patch.dict(os.environ, ECHO_MODEL="test")
    @patch("planner.choose", return_value=3)
    def test_platform(self, choose):
        r = process("demo", {})
        p = process("report", dict(token=r["token"], q="哪个平台净收下降了"))
        self.assertEqual(p["dim"], 1)
        choose.assert_not_called()
