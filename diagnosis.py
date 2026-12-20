from calendar import monthrange
from collections import Counter, defaultdict
from datetime import date, timedelta

names = {"paid": "实付", "refund": "退款额", "net": "净收", "margin": "贡献余额"}


def stats(rows):
    d = {"n": len(rows), "qty": sum(r["qty"] for r in rows)}
    for k in ["paid", "refund", "cost", "fee"]:
        d[k] = (
            sum(r[k] for r in rows)
            if rows and all(r[k] != None for r in rows)
            else None
        )
    d["net"] = None if d["refund"] == None else d["paid"] - d["refund"]
    d["margin"] = (
        None
        if None in (d["net"], d["cost"], d["fee"])
        else d["net"] - d["cost"] - d["fee"]
    )
    d["rate"] = (
        round(d["refund"] / d["paid"] * 100, 3)
        if d["paid"] and d["refund"] != None
        else None
    )
    return d


def diff(a, b, k):
    return None if a[k] == None or b[k] == None else a[k] - b[k]


def yuan(x):
    return "缺数据" if x == None else f"{x / 100:,.2f} 元"


def groupkey(r, dim):
    return tuple(r[k] for k in ["platform", "shop", "item", "sku"][:dim])


def report(rows, p):
    sel = [
        r
        for r in rows
        if (not p.get("platform") or r["platform"] == p["platform"])
        and (not p.get("shop") or r["shop"] == p["shop"])
    ]
    history = defaultdict(list)
    for r in sel:
        history[r["day"][:7]].append(r)
    if not history:
        raise ValueError("当前店铺无记录")
    month = p.get("month") or max(history)
    start = date.fromisoformat(month + "-01")
    prev = (
        start.replace(year=start.year - 1)
        if p.get("year")
        else start - timedelta(days=1)
    ).isoformat()[:7]
    now, old = history.get(month, []), history.get(prev, [])
    a, b = stats(now), stats(old)
    notes = []
    for label, rs in [(month, now), (prev, old)]:
        if not rs:
            notes.append(label + " 没有订单，无法判断是否漏导，暂停比较。")
            continue
        if len({r["day"] for r in rs}) < monthrange(*map(int, label.split("-")))[1]:
            notes.append(label + " 部分日期无订单，请核实报表是否覆盖整月。")
    if now and old and {groupkey(r, 2) for r in now} != {groupkey(r, 2) for r in old}:
        notes.append("两期店铺范围不同，请先确认是否有店铺漏导。")
    metric = p.get("metric") or ("net" if a["net"] != None else "paid")
    dim = int(p.get("dim", 4))
    if dim not in (1, 2, 4) or metric not in names:
        raise ValueError("分析维度异常")
    groups = defaultdict(lambda: [[], []])
    for i, rs in enumerate((now, old)):
        for r in rs:
            groups[groupkey(r, dim)][i].append(r)
    if p.get("key"):
        k = tuple(p["key"])
        if k not in groups:
            raise ValueError("请重新选择商品")
        rr = (
            [r for r in groups[k][0] if r["refund"]]
            if p.get("refundOnly")
            else groups[k][0] + groups[k][1]
        )
        page = max(0, int(p.get("page", 0)))
        return dict(
            total=len(rr),
            rows=[
                dict(
                    day=r["day"],
                    ref="***" + r["id"][-4:] if len(r["id"]) > 5 else "***",
                    source=r["source"],
                    refundSources=r["refundSources"],
                    costSource=r.get("costSource"),
                    paid=r["paid"],
                    refund=r["refund"],
                    reason=r["reason"],
                )
                for r in rr[page * 50 : page * 50 + 50]
            ],
        )
    data = []
    if len(groups) > 60000:
        raise ValueError("商品组过多，请按店铺或时间拆分后导入")
    for k, (x, y) in groups.items():
        u, v = stats(x), stats(y)
        change = diff(u, v, metric)
        if now and old and (not x or not y) and diff(a, b, metric) != None:
            change = (u[metric] or 0) - (v[metric] or 0)
        gap = diff(u, v, "rate")
        flags = []
        if not x or not y:
            flags.append("仅一期出现")
        elif min(len(x), len(y)) < 20:
            flags.append("样本较少")
        elif gap != None and gap >= 5:
            flags.append("退款占比升高")
        reasons = Counter(r["reason"] or "原因未填" for r in x if r["refund"])
        data.append(
            dict(
                key=k,
                current=u,
                previous=v,
                delta=change,
                flags=flags,
                reasons=reasons.most_common(3),
            )
        )
    data.sort(
        key=lambda r: (
            r["delta"] == None,
            (r["delta"] or 0) * (-1 if metric == "refund" else 1),
            -r["current"]["n"],
        )
    )
    change = diff(a, b, metric)
    summary = f"{month} {names[metric]} {yuan(a[metric])}。"
    if change == None:
        summary += "缺少可比数据，请检查日期和字段。"
    else:
        summary += f"相对 {prev} 变化 {yuan(change)}。"
        if data and data[0]["delta"] * (-1 if metric == "refund" else 1) < 0:
            t = data[0]
            summary += (
                "优先查 "
                + " / ".join(filter(None, t["key"]))
                + "，变化 "
                + yuan(t["delta"])
                + "。"
            )
            if "仅一期出现" in t["flags"]:
                summary += "核对上下架、改名和漏导。"
            elif t["reasons"]:
                summary += (
                    "本期退款原因按子单数统计，"
                    + "、".join(f"{s} {n} 笔" for s, n in t["reasons"])
                    + "。请核对原始售后记录。"
                )
            elif t["current"]["n"] < t["previous"]["n"]:
                summary += "子单减少，建议补充流量和转化报表核查。"
            else:
                summary += "核查单均实付、商品组合和促销费用。"
    parts = {}
    if change != None:
        for k in {
            "margin": ["paid", "refund", "cost", "fee"],
            "net": ["paid", "refund"],
        }.get(metric, [metric]):
            parts[k] = diff(a, b, k) * (1 if k == "paid" or metric == "refund" else -1)
        assert sum(parts.values()) == change == sum(t["delta"] for t in data)
    if p.get("search"):
        data = [
            g for g in data if p["search"].lower() in " ".join(g["key"][2:]).lower()
        ]
    offset = max(0, int(p.get("offset", 0)))
    drivers = []
    if change != None and metric != "refund":
        volume = round((a["n"] - b["n"]) * b["paid"] / b["n"])
        price = diff(a, b, "paid") - volume
        drivers.append(
            f"实付拆解 · 子单数 {b['n']} → {a['n']}，按上期单均实付计算，笔数变化影响 {yuan(volume)}，单均实付变化影响 {yuan(price)}。"
        )
    if change != None and a["rate"] != None and b["rate"] != None:
        drivers.append(f"退款占比 {b['rate']:.2f}% → {a['rate']:.2f}%。")
    if (
        now
        and old
        and len(now) >= 20
        and len(old) >= 20
        and monthrange(start.year, start.month)[1]
        != monthrange(*map(int, prev.split("-")))[1]
    ):
        drivers.append(
            "两月天数不同。若均已完整导入，日均实付 "
            + yuan(round(b["paid"] / monthrange(*map(int, prev.split("-")))[1]))
            + " → "
            + yuan(round(a["paid"] / monthrange(start.year, start.month)[1]))
            + "。"
        )
    daily = []
    for label, rs in [(month, now), (prev, old)]:
        days = defaultdict(list)
        for row in rs:
            days[int(row["day"][-2:])].append(row)
        daily.append(
            [
                stats(days[d])
                for d in range(1, monthrange(*map(int, label.split("-")))[1] + 1)
            ]
        )
    refunds = defaultdict(list)
    for row in now:
        if row["refund"]:
            refunds[groupkey(row, 4)].append(row)
    alert = None
    if refunds:
        key = max(refunds, key=lambda key: sum(z["refund"] for z in refunds[key]))
        current = refunds[key]
        before = [z for z in old if groupkey(z, 4) == key]
        change = (
            sum(z["refund"] for z in current) - sum(z["refund"] for z in before)
            if before and all(z["refund"] is not None for z in before)
            else None
        )
        alert = dict(
            key=key,
            count=len(current),
            amount=sum(z["refund"] for z in current),
            change=change,
            reasons=Counter(z["reason"] or "未填写" for z in current).most_common(3),
        )
    return dict(
        daily=daily,
        alert=alert,
        drivers=drivers,
        current=a,
        previous=b,
        month=month,
        prev=prev,
        warnings=notes,
        summary=summary,
        metric=metric,
        dim=dim,
        parts=parts,
        groups=data[offset : offset + 50],
        total=len(data),
        trend=[dict(month=m, **stats(history[m])) for m in sorted(history)],
    )
