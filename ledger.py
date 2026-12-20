"""Compile typed intent to read-only relational tools. All money is integer fen."""

import sqlite3
import threading
import time
from functools import lru_cache
from typing import Literal

from pydantic import BaseModel, ConfigDict

from diagnosis import report


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Literal[
        "net", "paid", "margin", "refund", "cost", "fee", "n", "qty", "rate", "avg"
    ]
    dim: Literal[1, 2, 4]
    month: str
    year: bool = False
    platform: str = ""
    shop: str = ""
    item: str = ""


def aggregate(expr):
    return f"CASE WHEN COUNT({expr})=COUNT(*) THEN SUM({expr}) END"


EXPR = {
    k: aggregate(v)
    for k, v in dict(
        paid="o.paid",
        refund="r.refund",
        net="o.paid-r.refund",
        margin="o.paid-r.refund-c.cost-c.fee",
        cost="c.cost",
        fee="c.fee",
        qty="o.qty",
    ).items()
}
EXPR.update(
    n="COUNT(*)",
    avg="AVG(o.paid)",
    rate="100.0*(" + EXPR["refund"] + ")/NULLIF(SUM(o.paid),0)",
)


def compile_sql(plan, tool, prev):
    filters = ["o.m IN (?,?)"]
    params = [plan.month, prev]
    for k in ("platform", "shop", "item"):
        if getattr(plan, k):
            filters.append("o." + k + "=?")
            params.append(getattr(plan, k))
    dims = ["o.m"]
    if tool == "groups":
        dims += ["o.platform", "o.shop", "o.item", "o.sku"][: plan.dim]
    if tool == "reasons":
        dims += ["r.reason"]
        filters.append("r.refund>0")
    cols = (
        ["n", "paid", "net", "refund", "margin", "cost", "fee", "qty", "avg", "rate"]
        if tool == "total"
        else ["n", "refund"]
        if tool == "reasons"
        else [plan.metric]
    )
    query = (
        "SELECT "
        + ", ".join(dims + [EXPR[k] + " AS " + k for k in cols])
        + "\nFROM orders o"
    )
    if not set(cols).isdisjoint({"net", "margin", "rate", "refund"}):
        query += "\nLEFT JOIN returns r ON r.line=o.line"
    if not set(cols).isdisjoint({"margin", "fee", "cost"}):
        query += "\nLEFT JOIN expenses c ON c.line=o.line"
    query += "\nWHERE " + " AND ".join(filters) + "\nGROUP BY " + ", ".join(dims)
    if tool == "reasons":
        query += " ORDER BY n DESC, refund DESC LIMIT 50"
    return query, params


class Ledger:
    def __init__(self, rows):
        self.rows = rows
        self.channels = {r["platform"] for r in rows}
        self.shops = {r["shop"] for r in rows}
        self.items = {r["item"] for r in rows}
        self.months = sorted({r["day"][:7] for r in rows})
        self.lock = threading.RLock()
        c = self.conn = sqlite3.connect(":memory:", check_same_thread=False)
        c.executescript("""
        PRAGMA temp_store=MEMORY;
        CREATE TABLE orders(line INTEGER PRIMARY KEY,m,platform,shop,item,sku,paid,qty);
        CREATE TABLE returns(line INTEGER PRIMARY KEY,refund,reason);
        CREATE TABLE expenses(line INTEGER PRIMARY KEY,cost,fee);
        """)
        c.executemany(
            "INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)",
            (
                (
                    i,
                    r["day"][:7],
                    r["platform"],
                    r["shop"],
                    r["item"],
                    r["sku"],
                    r["paid"],
                    r["qty"],
                )
                for i, r in enumerate(rows)
            ),
        )
        c.executemany(
            "INSERT INTO returns VALUES(?,?,?)",
            (
                (i, r["refund"], r["reason"] or "原因未填")
                for i, r in enumerate(rows)
                if r["refund"] is not None
            ),
        )
        c.executemany(
            "INSERT INTO expenses VALUES(?,?,?)",
            (
                (i, r["cost"], r["fee"])
                for i, r in enumerate(rows)
                if r["cost"] is not None or r["fee"] is not None
            ),
        )
        c.execute("CREATE INDEX period ON orders(m,platform,shop)")
        c.commit()
        c.execute("PRAGMA query_only=ON")
        c.row_factory = sqlite3.Row
        self.cached = lru_cache(8)(self._report)
        self.recent = {}

    def execute(self, plan, tool, prev):
        sql, params = compile_sql(plan, tool, prev)
        with self.lock:
            key = (sql, tuple(params))
            if key in self.recent:
                rows = self.recent[key]
                return rows, dict(
                    sql=sql, params=params, rows=len(rows), tool=tool, cached=True
                )
            end = time.monotonic() + 6
            self.conn.set_progress_handler(lambda: int(time.monotonic() > end), 20000)
            try:
                rows = [dict(r) for r in self.conn.execute(sql, params)]
            except sqlite3.Error as exc:
                raise ValueError("查询中断，请缩小时间或店铺范围") from exc
            finally:
                self.conn.set_progress_handler(None, 0)
            if len(rows) <= 10000:
                if len(self.recent) >= 6:
                    self.recent.pop(next(iter(self.recent)))
                self.recent[key] = rows
        return rows, dict(
            sql=sql, params=params, rows=len(rows), tool=tool, cached=False
        )

    def _report(self, items):
        p = dict(items)
        rows = (
            self.rows
            if not p.get("item")
            else [r for r in self.rows if r["item"] == p["item"]]
        )
        return report(rows, p)

    def dashboard(self, p):
        keys = (
            "month",
            "year",
            "dim",
            "platform",
            "shop",
            "item",
            "metric",
            "offset",
            "search",
        )
        pairs = tuple((k, p[k]) for k in keys if k in p and p[k] not in ("", None))
        if p.get("key"):
            return self._report(
                pairs
                + (
                    ("key", p["key"]),
                    ("page", p.get("page", 0)),
                    ("refundOnly", bool(p.get("refundOnly"))),
                )
            )
        return self.cached(pairs)
