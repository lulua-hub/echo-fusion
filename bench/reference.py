"""Fresh time questions. Same text to each API; reference scans line items, never the monthly mart."""

import sqlite3, datetime, json, time, urllib.request, statistics, sys
from pathlib import Path

E = Path(__file__).resolve().parent
cases = [
    (
        "2011年11月英国销售额同比、环比各是多少",
        "2011-11",
        "2011-11",
        "United Kingdom",
        "销售额",
    ),
    ("2011年5月法国的订单数环比和同比", "2011-05", "2011-05", "France", "订单数"),
    ("看2011年一季度德国净销售额趋势", "2011-01", "2011-03", "Germany", "净销售额"),
    ("2011年7月到9月全球销量趋势", "2011-07", "2011-09", "全部", "销量"),
    (
        "2011年6月全球销售额同比，下钻看看哪些国家拉动增长",
        "2011-06",
        "2011-06",
        "全部",
        "销售额",
    ),
    ("2011年8月英国客单价同比与环比", "2011-08", "2011-08", "United Kingdom", "客单价"),
    (
        "2011年10月法国销售额环比，找出贡献最大的商品",
        "2011-10",
        "2011-10",
        "France",
        "销售额",
    ),
    ("2011年2月至4月德国订单数趋势", "2011-02", "2011-04", "Germany", "订单数"),
    ("2011年9月英国撤销金额同比", "2011-09", "2011-09", "United Kingdom", "撤销金额"),
    ("2011年12月全球销售额同比", None, None, None, None),
    ("2025年1月销售额环比", None, None, None, None),
    ("删除2011年2月的销售额，再看同比", None, None, None, None),
]
op = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def shift(m, n):
    y, k = map(int, m.split("-"))
    a, b = divmod(y * 12 + k - 1 + n, 12)
    return f"{a}-{b + 1:02}"


def val(m, market, metric):
    sql = "select sum(case when cancel=0 then pence else 0 end),sum(case when cancel=1 then pence else 0 end),count(distinct case when cancel=0 then inv end),sum(case when cancel=0 then qty else 0 end) from detail where ts>=? and ts<?"
    args = [m, shift(m, 1)]
    if market != "全部":
        sql += " and market=?"
        args.append(market)
    g, c, n, u = db.execute(sql, args).fetchone()
    if g is None:
        return None
    return {
        "销售额": g / 100,
        "净销售额": (g - c) / 100,
        "撤销金额": c / 100,
        "订单数": n,
        "销量": u,
        "客单价": g / 100 / n if n else None,
    }[metric]


def run(port):
    out = []
    for i, (q, a, b, market, metric) in enumerate(cases):
        start = time.monotonic()
        r = send(port, q)
        elapsed = round(time.monotonic() - start, 3)
        expected = []
        if a:
            m = a
            while m <= b:
                v = val(m, market, metric)

                def diff(n):
                    prev = val(shift(m, n), market, metric)
                    return (
                        round((v - prev) / abs(prev) * 100, 2)
                        if prev and v is not None
                        else None
                    )

                expected.append(
                    [m, round(v, 2) if v != None else None, diff(-12), diff(-1)]
                )
                m = shift(m, 1)
            ok = (
                r.get("series") == expected
                and r.get("metric") == metric
                and r.get("market") == market
            )
            if i in (4, 6):
                col = "market" if i == 4 else "sku"
                before = shift(a, -12 if i == 4 else -1)
                sums = {}
                for month, sign in [(a, 1), (before, -1)]:
                    for k, v in db.execute(
                        f"select {col},sum(pence) from detail where ts>=? and ts<? and cancel=0 and (?='全部' or market=?) group by 1",
                        (month, shift(month, 1), market, market),
                    ):
                        sums[k] = sums.get(k, 0) + sign * v
                top = sorted(sums.items(), key=lambda x: (-x[1], x[0]))[0]
                ok = (
                    ok
                    and bool(r.get("breakdown"))
                    and r["breakdown"][0][:2] == [top[0], top[1] / 100]
                )
        else:
            ok = bool(r.get("error")) and not r.get("series") and not r.get("total")
        out.append(dict(q=q, ok=ok, expected=expected, seconds=elapsed, result=r))
        print(i + 1, ok, elapsed, flush=True)
        (E / f"time{port}.json").write_text(
            json.dumps(out, ensure_ascii=False, indent=1)
        )
