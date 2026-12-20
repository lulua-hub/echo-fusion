import os
import re
import threading

from diagnosis import names

lock = threading.Lock()
engine = None


def choose(prompt, options):
    global engine
    from llama_cpp import Llama, LlamaGrammar

    with lock:
        if engine is None:
            engine = Llama(
                model_path=os.environ["ECHO_MODEL"],
                n_ctx=2048,
                n_threads=4,
                n_gpu_layers=0,
                verbose=False,
            )
        s = "仅选择最合适的工具，返回编号。" + str(dict(enumerate(options)))
        grammar = LlamaGrammar.from_string(
            "root ::= " + " | ".join(f'"{i}"' for i in range(len(options))),
            verbose=False,
        )
        t = (
            "<|im_start|>system\n"
            + s
            + "<|im_end|>\n<|im_start|>user\n"
            + prompt.replace("<", "＜")
            + "<|im_end|>\n<|im_start|>assistant\n"
        )
        return int(
            engine(t, temperature=0, grammar=grammar, max_tokens=3)["choices"][0][
                "text"
            ]
        )


import time
from datetime import date, timedelta
from typing import TypedDict

from langgraph.graph import END, START, StateGraph

from diagnosis import yuan
from ledger import Intent, Ledger

LABEL = {
    **names,
    "cost": "成本",
    "fee": "费用",
    "n": "子单数",
    "qty": "销量",
    "avg": "单均实付",
    "rate": "退款占比",
}
KB = {
    "net": "按原单付款月归属，净收等于实付减成功退款，不等于平台打款。",
    "paid": "实付取子单买家支付金额。父单金额需先分摊。",
    "margin": "贡献余额扣除成功退款、商品成本及行费用，不含退货回库和未列支出。",
    "refund": "退款只计成功退款，关联原支付月份，近期订单可能尚未完成售后。",
    "cost": "成本按单件成本乘购买数量，不抵扣退回库存。",
    "fee": "费用合计取订单行已分摊费用，不能推断其中投流开支。",
    "n": "去重后的子单笔数，同一买家可能有多个子单。",
    "qty": "已付子单购买件数之和，未扣除退货数量。",
    "avg": "单均实付按实付合计除以子单笔数，不能相加。",
    "rate": "退款占比按成功退款金额除以实付金额计算，不能用各店百分比的平均值代替。",
}
ALIASES = {
    "rate": "退款率|退款占比|退款比例",
    "avg": "客单价|单均|平均每笔",
    "margin": "贡献余额|贡献利润|赚了|亏了",
    "net": "净收|净销售额",
    "qty": "销量|卖出|多少件",
    "n": "几笔|子单数|订单数|多少笔",
    "cost": "成本",
    "fee": "费用",
    "refund": "退款|退了多少钱",
    "paid": "实付|销售额|成交额",
}


class State(TypedDict, total=False):
    db: Ledger
    req: dict
    plan: Intent
    log: list
    sql: list
    prev: str
    totals: dict
    groups: list
    reasons: list
    result: dict
    model: bool
    explicit: bool
    stop: bool


def match(s, choices, default):
    hits = [x for x in choices if x and x in s]
    hits = [x for x in hits if not any(x != y and x in y for y in hits)]
    if len(hits) > 1:
        raise ValueError("请每次限定一个平台、店铺或商品，或按全部平台比较")
    return hits[0] if hits else default


def resolve(s):
    db, p = s["db"], s["req"]
    q = p["q"].strip()[:180]
    if re.search(
        r"删除|写入|改写|清空|预测|利润率|转化率|流量|广告|天气|[;；]|[0-9]日|季度|到[0-9]|至[0-9]|最近|本周|昨天|今天|同比.*环比|环比.*同比",
        q,
    ):
        raise ValueError(
            "仅支持整月账本对比。请一次选择同比或环比，暂不支持预测、写入或流量分析。"
        )
    platform = match(q, db.channels, p.get("platform", ""))
    if re.search("全部平台|所有平台|跨平台|哪个平台|各平台", q):
        platform = ""
    for ch in ["淘宝", "天猫", "京东", "抖音", "拼多多", "快手", "小红书"]:
        if (
            ch in q
            and ch not in db.channels
            and not any(ch in name and name in q for name in db.channels)
        ):
            raise ValueError("账本没有该平台，请检查导入范围")
    shop = match(
        q, db.shops, p.get("shop", "") if platform == p.get("platform", "") else ""
    )
    if re.search("全部店|所有店|哪个店|各店", q):
        shop = ""
    item = match(q, db.items, p.get("item", ""))
    if re.search("全部商品|所有商品|哪个商品|各商品", q):
        item = ""
    if re.search("「.+?」", q) and re.search("「(.+?)」", q)[1] not in db.items:
        raise ValueError("请核对商品全名")
    month = p.get("month") or db.months[-1]
    m = re.search(r"(?:(20\d\d)[年/-])?(\d{1,2})月", q) or re.search(
        r"(20\d\d)[/-](\d\d)", q
    )
    if not m and re.search(r"20\d\d年", q):
        raise ValueError("商家账本请指定月份")
    if m:
        month = f"{m[1] or month[:4]}-{int(m[2]):02}"
    elif "上个月" in q:
        month = (date.fromisoformat(month + "-01") - timedelta(days=1)).isoformat()[:7]
    if month not in db.months:
        raise ValueError("该月份没有导入数据")
    year = (
        True
        if re.search("同比|去年同期", q)
        else False
        if re.search("环比|上月", q)
        else bool(p.get("year"))
    )
    d = date.fromisoformat(month + "-01")
    prev = (d.replace(year=d.year - 1) if year else d - timedelta(days=1)).isoformat()[
        :7
    ]
    metric = next((k for k, w in ALIASES.items() if re.search(w, q)), None)
    dim = (
        4
        if re.search("商品|货号|单品|SKU", q)
        else 2
        if "店铺" in q
        else 1
        if "平台" in q
        else None
    )
    mode = "结构化解析"
    ai = bool(os.getenv("ECHO_MODEL")) and not p.get("fast")
    follow = bool(re.search("换成|改成|换到|呢|继续|同比|环比|拆开|再看", q))
    if re.search("到手的钱|到手收入|净进账", q):
        metric = "net"
    if re.search("赚的|赚得|赚钱|赚的钱|盈利|赚少|少赚", q):
        metric = "margin"
    if not metric and not follow:
        if ai:
            try:
                i = choose(
                    "到手收入用净收，赚多少钱用贡献余额。" + q,
                    list(LABEL.values()) + ["无关问题"],
                )
                metric = list(LABEL)[i] if i < len(LABEL) else "other"
                mode = "本地模型识别"
            except Exception:
                mode = "模型不可用，规则接管"
                ai = False
        if not metric:
            if re.search("到手|收入|进账|少赚|少了|诊断", q):
                metric = "net"
            elif not dim:
                raise ValueError("请说明指标，例如净收、实付、销量或退款占比")
    if metric == "other":
        raise ValueError("问题超出账本口径")
    metric = metric or p.get("focus") or p.get("metric") or "net"
    plan = Intent(
        metric=metric,
        month=month,
        platform=platform,
        shop=shop,
        item=item,
        year=year,
        dim=dim or int(p.get("dim", 4)),
    )
    return dict(
        plan=plan,
        log=[mode, "查口径 · " + LABEL[metric]],
        sql=[],
        prev=prev,
        model=ai,
        explicit=bool(
            dim
            or follow
            or not re.search(
                "为什么|怎么|原因|为何|哪|诊断|查查|拖累|异常|影响|少了|下降|增长|增加",
                q,
            )
        ),
        groups=[],
        reasons=[],
    )


def total(s):
    a, sql = s["db"].execute(s["plan"], "total", s["prev"])
    t = {v["m"]: v for v in a}
    plan = s["plan"]
    if plan.month not in t:
        raise ValueError("当前筛选下无订单，请检查月份、店铺及商品")
    stop = any(t.get(m, {}).get(plan.metric) == None for m in [plan.month, s["prev"]])
    return dict(
        totals=t,
        sql=[sql],
        log=s["log"] + ["两期汇总", "缺基期或字段，停止归因" if stop else "检查可比性"],
        stop=stop,
    )


def observe(s):
    plan = s["plan"]
    q = s["req"]["q"]
    log = s["log"][:]
    a, b = [s["totals"][m] for m in (plan.month, s["prev"])]
    if not s["explicit"]:
        dim = (
            4
            if a["refund"] != None and b["refund"] != None and a["refund"] > b["refund"]
            else 1
        )
        if s["model"]:
            try:
                brief = {
                    k: a[k] - b[k]
                    for k in ["paid", "refund", "cost", "fee"]
                    if None not in (a[k], b[k])
                }
                idx = choose(
                    q + "。已查到变化（分）" + str(brief) + "。异常退款宜追查商品。",
                    ["比较平台", "定位店铺", "核查商品及退款"],
                )
                dim = [1, 2, 4][idx]
                log.append("本地模型根据实查差额选工具")
            except Exception:
                log.append("模型不可用，按差额选择")
        plan = plan.model_copy(update={"dim": dim})
    return dict(plan=plan, log=log)


def groups(s):
    rows, sql = s["db"].execute(s["plan"], "groups", s["prev"])
    return dict(
        groups=rows,
        sql=s["sql"] + [sql],
        log=s["log"] + ["分组 · " + {1: "平台", 2: "店铺", 4: "商品"}[s["plan"].dim]],
    )


def branch(s):
    p = s["plan"]
    now = s["totals"][p.month]
    past = s["totals"][s["prev"]]
    return (
        "reasons"
        if now["refund"]
        and (
            p.metric in ("refund", "rate")
            or (past["refund"] != None and now["refund"] > past["refund"])
        )
        else "verify"
    )


def reasons(s):
    rows, sql = s["db"].execute(s["plan"], "reasons", s["prev"])
    return dict(
        reasons=[r for r in rows if r["m"] == s["plan"].month][:3],
        sql=s["sql"] + [sql],
        log=s["log"] + ["查售后原因"],
    )


def value(k, v):
    if v is None:
        return "缺数据"
    if k == "rate":
        return f"{v:.2f}%"
    if k == "n":
        return f"{v} 笔"
    if k == "qty":
        return f"{v} 件"
    return yuan(v)


def verify(s):
    x = s["plan"]
    k = x.metric
    cfg = x.model_dump()
    cfg["metric"] = (
        k
        if k in names
        else {"rate": "refund", "avg": "paid", "cost": "margin", "fee": "margin"}.get(
            k, "paid"
        )
    )
    r = s["db"].dashboard(cfg)
    for m, side in [(x.month, "current"), (s["prev"], "previous")]:
        if m not in s["totals"]:
            continue
        t = s["totals"][m]
        ref = r[side]
        if (
            t["qty"] != ref["qty"]
            or abs(t["avg"] - ref["paid"] / ref["n"]) > 0.0001
            or (
                t["rate"] is not None
                and round(t["rate"], 3) != ref["rate"]
                and abs(t["rate"] - ref["rate"]) > 0.00051
            )
        ):
            raise ValueError("派生指标核对失败")
        for field in ("paid", "net", "refund", "cost", "fee", "margin", "n"):
            if t[field] != ref[field]:
                raise ValueError("SQL 与订单汇总不符，已停止输出")
        if (
            not s["stop"]
            and k not in ("avg", "rate")
            and sum(z[k] for z in s["groups"] if z["m"] == m) != t[k]
        ):
            raise ValueError("分组核对失败")
    a = s["totals"][x.month][k]
    b = s["totals"].get(s["prev"], {}).get(k)
    rank = {}
    for row in s["groups"]:
        key = tuple(row[c] for c in ["platform", "shop", "item", "sku"][: x.dim])
        pair = rank.setdefault(key, [None, None] if k in ("avg", "rate") else [0, 0])
        pair[int(row["m"] == x.month)] = row[k]
    changes = [(key, y - z) for key, (z, y) in rank.items() if None not in (z, y)]
    descending = k in ("refund", "rate", "cost", "fee")
    q = s["req"]["q"]
    if re.search("增加最多|涨得最多|增长最多|拉动最大", q):
        descending = True
    if re.search("下降最多|减少最多|跌得最多", q):
        descending = False
    changes.sort(key=lambda t: t[1], reverse=descending)
    summary = f"{x.month} {LABEL[k]} {value(k, a)}。"
    if s["stop"]:
        summary += "基期或指标数据不全，暂停比较。"
    else:
        change = lambda n: f"{n:+.2f} 个百分点" if k == "rate" else value(k, n)
        summary += f"较 {s['prev']} 变化 {change(a - b)}。"
        if changes:
            key, v = changes[0]
            summary += (
                ("变化额最大" if descending else "变化额最小")
                + "的是 "
                + " / ".join(filter(None, key))
                + "，变化 "
                + change(v)
                + "。"
            )
        if k in ("net", "margin") and a < b:
            impacts = r["parts"]
            worst = min(impacts, key=impacts.get)
            summary += (
                "按金额拆解，最大负向项为"
                + LABEL[worst]
                + "，影响 "
                + yuan(impacts[worst])
                + "。"
            )
        if s["reasons"]:
            summary += (
                "当前范围退款原因（按子单）"
                + "、".join(f"{z['reason']} {z['n']} 笔" for z in s["reasons"])
                + "。需核实原单。"
            )
    log = s["log"] + ["SQL 与订单汇总核对通过"]
    return dict(
        result=dict(
            **r,
            year=x.year,
            scope=x.model_dump(),
            focus=k,
            answer=summary,
            trace=log,
            queries=s["sql"],
            knowledge=KB[k],
            values=[b, a],
            leaders=changes[:5],
        )
    )


graph = StateGraph(State)
for f in [resolve, total, observe, groups, reasons, verify]:
    graph.add_node(f.__name__, f)
for a, b in [
    (START, "resolve"),
    ("resolve", "total"),
    ("observe", "groups"),
    ("reasons", "verify"),
    ("verify", END),
]:
    graph.add_edge(a, b)
graph.add_conditional_edges("total", lambda s: "verify" if s["stop"] else "observe")
graph.add_conditional_edges("groups", branch)
flow = graph.compile()


def run(db, p):
    if not str(p.get("q", "")).strip():
        return db.dashboard(p)
    start = time.monotonic()
    out = flow.invoke(dict(db=db, req=p))["result"]
    out["ms"] = round((time.monotonic() - start) * 1000, 2)
    out["summary"] = out["answer"]
    return out
