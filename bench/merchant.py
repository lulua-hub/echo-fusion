"""Standalone reproducible cross-version adapter. Run base and candidate in separate processes."""

import random, base64, statistics, time, sys, json, os
from pathlib import Path

sys.path.insert(0, str(Path(sys.argv[1]).resolve()))
os.environ.pop("ECHO_MODEL", None)
from server import process
from ingest import read


def fixture(seed):
    rng = random.Random(seed)
    files = []
    rows = []
    for platform in ["淘宝", "抖音"]:
        shop = {"淘宝": "松树店", "抖音": "白云店"}[platform]
        data = ["子订单号,付款时间,商品名称,数量,实付,已退款金额,单件成本,费用"]
        for month in ["2025-04", "2026-03", "2026-04"]:
            for i in range(rng.randint(40, 60)):
                product = rng.choice(["蓝色水杯", "运动背包", "收纳盒"])
                qty = rng.randint(1, 4)
                paid = qty * rng.randint(31, 95)
                refund = rng.choice([0, 0, 0, rng.randint(1, 25)])
                cost = rng.randint(5, 19)
                fee = rng.randint(2, 9)
                data.append(
                    f"{month}{i},{month}-{1 + i % 28:02},{product},{qty},{paid},{refund},{cost},{fee}"
                )
                rows.append(
                    (
                        month,
                        platform,
                        product,
                        qty,
                        paid * 100,
                        refund * 100,
                        cost * qty * 100,
                        fee * 100,
                    )
                )
        f = dict(
            name="demo.csv",
            data=base64.b64encode("\n".join(data).encode()).decode(),
            platform=platform,
            shop=shop,
            kind="订单",
            unit="元",
        )
        f["map"] = read(f)[0]["map"]
        files.append(f)
    return files, rows


# q, metric, platform, item, month, year
cases = [
    ("哪个平台净收下降了", "net"),
    ("看商品退款额", "refund"),
    ("各平台实付同比", "paid", "", "", "2026-04", True),
    ("各店铺贡献余额", "margin"),
    ("抖音净收", "net", "抖音"),
    ("换成淘宝呢", "net", "淘宝"),
    ("再看3月呢", "net", "淘宝", "", "2026-03"),
    ("淘宝蓝色水杯实付", "paid", "淘宝", "蓝色水杯"),
    ("白云店退款额", "refund", "抖音"),
    ("2026年3月商品净收", "net", "", "", "2026-03"),
    ("各平台销量", "qty"),
    ("各平台子单数", "n"),
    ("各商品成本", "cost"),
    ("各店铺费用", "fee"),
    ("单均实付", "avg"),
    ("退款占比", "rate"),
]


def expected(rows, k, ch="", item="", month="2026-04", year=False):
    def v(m):
        r = [
            t
            for t in rows
            if t[0] == m and (not ch or t[1] == ch) and (not item or t[2] == item)
        ]
        qty, paid, refund, cost, fee = [sum(t[j] for t in r) for j in range(3, 8)]
        return dict(
            n=len(r),
            qty=qty,
            paid=paid,
            refund=refund,
            cost=cost,
            fee=fee,
            net=paid - refund,
            margin=paid - refund - cost - fee,
            avg=paid / len(r),
            rate=100 * refund / paid,
        )[k]

    return [
        v("2025-04" if year else "2026-03") if month == "2026-04" else None,
        v(month),
    ]


results = []
for seed in (81, 123, 2027):
    files, rows = fixture(seed)
    token = process("import", {"files": files})["token"]
    memory = {}
    for i, (q, k, *scope) in enumerate(cases):
        if i not in (5, 6):
            memory = {"month": "2026-04", "metric": "net", "dim": 4, "year": False}
        start = time.perf_counter()
        r = process("report", dict(token=token, q=q, fast=True, **memory))
        ms = (time.perf_counter() - start) * 1000
        memory = {
            **memory,
            **r.get("scope", {}),
            "metric": r["metric"],
            "year": r["year"],
            "dim": r["dim"],
            "month": r["month"],
            "focus": r.get("focus", r["metric"]),
        }
        target = expected(rows, k, *scope)
        got = r.get("values", [r["previous"][r["metric"]], r["current"][r["metric"]]])
        ok = memory["focus"] == k and all(
            a == b or (a != None and b != None and abs(a - b) < 0.00001)
            for a, b in zip(got, target)
        )
        results.append(
            dict(
                seed=seed,
                q=q,
                expected=target,
                actual=got,
                ok=ok,
                ms=round(ms, 3),
                common=i < 4,
            )
        )
    process("delete", dict(token=token))
for part in (
    results,
    [r for r in results if r["common"]],
    [r for r in results if not r["common"]],
):
    print(
        sum(r["ok"] for r in part), len(part), statistics.median(r["ms"] for r in part)
    )
print(set(r["q"] for r in results if not r["ok"]))
Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=False, indent=2))

if Path(sys.argv[1]).resolve() == Path(__file__).resolve().parents[1]:
    assert all(r["ok"] for r in results)
