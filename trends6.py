"""LangGraph time-series analyst. Model proposes tool calls. Only the compiler can emit SQL."""

import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from typing import Literal, TypedDict

from fastapi.responses import FileResponse
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field

import brain

ROOT = Path(__file__).resolve().parent
D = ROOT / "data/uci"
URI = (
    Path(os.environ.get("ECHO_UCI", D / "uk.db")).resolve().as_uri()
    + "?mode=ro&immutable=1"
)


def query(sql, args):
    with closing(sqlite3.connect(URI, uri=True)) as c:
        c.execute("pragma query_only=on")
        deadline = time.monotonic() + 5
        c.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
        return c.execute(sql, args).fetchall()


MARKETS = [r[0] for r in query("select distinct market from monthly", [])]
CN = dict(
    zip(
        "澳大利亚 奥地利 巴林 比利时 百慕大 巴西 加拿大 海峡群岛 塞浦路斯 捷克 丹麦 爱尔兰 欧共体 芬兰 法国 德国 希腊 香港 冰岛 以色列 意大利 日本 韩国 黎巴嫩 立陶宛 马耳他 荷兰 尼日利亚 挪威 波兰 葡萄牙 南非 沙特 新加坡 西班牙 瑞典 瑞士 泰国 美国 阿联酋 英国 未指定 西印度群岛".split(),
        sorted(MARKETS),
    )
)
CN.update(
    {
        "英国": "United Kingdom",
        "德国": "Germany",
        "法国": "France",
        "美国": "USA",
        "爱尔兰": "EIRE",
        "全球": "全部",
        "所有国家": "全部",
    }
)
METRICS = {
    "销售额": "sum(gross)/100.0",
    "净销售额": "(sum(gross)-sum(credits))/100.0",
    "客单价": "sum(gross)/100.0/nullif(sum(invoices),0)",
    "撤销金额": "sum(credits)/100.0",
    "订单数": "sum(invoices)",
    "销量": "sum(units)",
}


class Ask(BaseModel):
    text: str = Field(min_length=1, max_length=240)
    previous: str = Field(default="", max_length=240)
    mode: Literal["agent", "fast"] = "agent"


class S(TypedDict, total=False):
    q: Ask
    a: str
    b: str
    market: str
    metric: str
    task: str
    trace: list
    series: list
    breakdown: list
    sql: list
    note: str
    tool: str
    compare: int
    peak: list


def shift(m, n):
    y, k = map(int, m.split("-"))
    a, b = divmod(y * 12 + k - 1 + n, 12)
    return f"{a}-{b + 1:02}"


def dates(t):
    x = re.search(r"(20\d\d)年?([一二三四1234])季度", t.replace("第", ""))
    if x:
        j = ("一二三四".find(x[2]) + 1) or int(x[2])
        m = f"{x[1]}-{j * 3 - 2:02}"
        return m, shift(m, 2)
    pat = r"(20\d\d)[年/-](\d{1,2})月?(?:\s*(?:到|至|~|—|－|-)\s*(?:(20\d\d)[年/-])?(\d{1,2})月?)?"
    x = re.search(pat, t)
    if x:
        if not 1 <= int(x[2]) <= 12 or x[4] and not 1 <= int(x[4]) <= 12:
            raise ValueError("月份应为 1 至 12。")
        return f"{x[1]}-{int(x[2]):02}", f"{x[3] or x[1]}-{int(x[4] or x[2]):02}"
    x = re.search(r"(20\d\d)年", t)
    if x:
        return x[1] + "-01", x[1] + "-12"
    return None


def region(t):
    places = {v for k, v in CN.items() if k in t and v != "全部"}
    places.update(
        k for k in MARKETS if re.search(r"\b" + re.escape(k) + r"\b", t, re.I)
    )
    if len(places) > 1:
        raise ValueError("一次请指定一个市场，或用全球按国家拆解。")
    if places:
        return places.pop()
    if "全球" in t or "所有国家" in t or "全部" in t:
        return "全部"
    if re.search("中国|大陆|俄罗斯|印度|墨西哥|越南|台湾|马来西亚|土耳其", t):
        raise ValueError("当前市场无可用数据。")


def calendar(x):
    t = x["q"].text
    prior = x["q"].previous
    if re.search(
        r"删除|删掉|写入|转账|清空|改写|修改|插入|更新|drop|insert|delete|update|;|；|利润|毛利|预测|转化率|最近|上个月|今天|[0-9]日",
        t,
        re.I,
    ):
        raise ValueError("仅支持历史整月只读分析，不能写入、预测或计算未收录指标。")
    pair = dates(t) or dates(prior)
    if not pair:
        raise ValueError("请指定完整年月，例如 2011年8月。")
    a, b = pair
    if a < "2009-12" or b > "2011-11" or b < a:
        raise ValueError(
            "可比较的完整月份为 2009年12月至2011年11月，2011年12月只记录到9日。"
        )
    market = region(t) or (region(prior) if prior else None) or "全部"
    return dict(
        a=a,
        b=b,
        market=market,
        trace=[f"检查数据范围 · {a} 至 {b} · {market}"],
        sql=[],
        breakdown=[],
        note="",
    )


def infer(sys, ctx, options):
    # Decode a single option ID instead of generating an unconstrained tool name.
    menu = " ".join(str(i + 1) + "=" + v for i, v in enumerate(options))
    number, sec = brain.infer(
        "分类任务。"
        + sys
        + " 以下为可选编号："
        + menu
        + "。仅输出正确选项的一个阿拉伯数字。",
        brain.safe(ctx),
        options,
        len(options),
    )
    return options[int(number) - 1], sec


def planner(x):
    q = x["q"]
    t = q.text
    exact = next((k for k in sorted(METRICS, key=len, reverse=True) if k in t), None)
    synonyms = {
        "销量": r"卖出.*件|总件数|卖了几件",
        "订单数": r"成交.*笔|多少单|几笔订单",
        "客单价": r"每笔.*平均|平均.*每单|平均.*每笔",
        "撤销金额": r"退回.*钱|冲销金额|退了多少钱",
        "净销售额": r"扣掉退货|扣除退货",
    }
    exact = exact or next(
        (key for key, pattern in synonyms.items() if re.search(pattern, t)), None
    )
    trace = x["trace"][:]
    if (
        q.mode == "fast"
        or ("下钻" not in t or re.search("国家|地区|市场|商品|货号", t))
        and exact
        and re.search("趋势|同比|环比|下钻|拆解|去年同月", t)
        and not re.search("波动|涨幅|跌幅|变化最大", t)
    ):
        metric = exact or next(
            (k for k in sorted(METRICS, key=len, reverse=True) if k in q.previous), None
        )
        if not metric:
            raise ValueError("快速模式请写明指标，或切换为智能规划。")
        task = (
            "下钻"
            if re.search(
                "下钻|贡献|拆解|原因|拉动|拖累|哪些国家|货号|地方|来自|哪些商品|按商品|按国家|哪儿|为什么|追查|归因",
                t,
            )
            else "趋势"
        )
        trace.append("快速模式 · 直接编译明确口径")
    else:
        metric = exact
        if not metric and q.previous and re.search("换成|改为|也看|那里|呢|那边", t):
            metric = next(
                (k for k in sorted(METRICS, key=len, reverse=True) if k in q.previous),
                None,
            )
        if not metric:
            metric, secs = infer(
                "判断提问单位。卖出多少件看销量，成交多少笔看订单数，扣掉退货收入看净销售额，平均每笔消费看客单价，退回金额看撤销金额，收入总和看销售额，无关问题选澄清。",
                ("上一问 " + q.previous + "。" if q.previous else "") + "本次 " + t,
                list(METRICS) + ["澄清"],
            )
            trace.append(f"Qwen3 指标识别 · {metric} · {secs} 秒")
            if metric == "澄清":
                raise ValueError("请说明指标，例如销售额、客单价或销量。")
        task, secs = infer(
            "仅报告数值、同比、环比、走势选趋势。追查来源、地区、货号、拆解变化、贡献排名选下钻。找变化最大的月份选波动。",
            t,
            ["趋势", "下钻", "波动"],
        )
        trace.append(f"Qwen3 规划 · {metric} {task} · {secs} 秒")
        if task == "波动" and x["a"] == x["b"]:
            task = "趋势"
            trace.append("只有一个月份，停止跨月波动分析")
        if task == "下钻" and not re.search(
            "贡献|来源|哪些|拆|下钻|找|谁|原因|为何|拉动|拖累|推动|分解|为什么|排名|排行|归因|驱动|带动|影响|分布|来自|表现|涨得|跌得|主要|结构|构成|增长点",
            t,
        ):
            task = "趋势"
            trace.append("最小查询范围 · 无细分请求")
    return dict(metric=metric, task=task, trace=trace)


def rollup(x):
    market = x["market"]
    metric = x["metric"]
    a = x["a"]
    b = x["b"]
    clause = "" if market == "全部" else " AND market=?"
    args = [shift(a, -12), b] + ([] if not clause else [market])
    sql = (
        "SELECT m, "
        + METRICS[metric]
        + " AS value FROM monthly WHERE m BETWEEN ? AND ?"
        + clause
        + " GROUP BY m ORDER BY m"
    )
    lookup = dict(query(sql, args))
    rows = []
    m = a
    while m <= b:
        v = lookup.get(m)

        def change(n):
            prev = lookup.get(shift(m, n))
            if prev is None or prev == 0 or v is None:
                return None
            return round((v - prev) / abs(prev) * 100, 2)

        rows.append([m, None if v is None else round(v, 2), change(-12), change(-1)])
        m = shift(m, 1)
    if all(r[1] is None for r in rows):
        raise ValueError("该市场在所选时间内没有有效记录。")
    return dict(
        series=rows,
        sql=[[sql, args]],
        trace=x["trace"] + [f"查询月汇总 · {len(rows)} 个时间点，补查去年同期与上月"],
    )


def observe(x):
    t = x["q"].text
    row = x["series"][-1]
    trace = x["trace"][:]
    if len(x["series"]) > 1 and (
        x["task"] == "波动" or re.search("波动最大|变化最大|涨幅最大|跌幅最大", t)
    ):
        idx = 2 if "同比" in t else 3
        valid = [r for r in x["series"] if r[idx] != None]
        if not valid:
            return dict(tool="完成", note="缺少可比基期。")
        k = (
            min(valid, key=lambda r: r[idx])
            if "跌幅" in t
            else max(valid, key=lambda r: r[idx] if "涨幅" in t else abs(r[idx]))
        )
        return dict(
            tool="完成",
            peak=k,
            note=f"区间极值月 {k[0]}，{'同比' if idx == 2 else '环比'} {k[idx]}%。",
            trace=trace + ["比较各月变化率 · 排除不可比月份"],
        )
    if x["task"] != "下钻":
        if not re.search("拆解|拉动|贡献|下钻|拖累|按国家|按商品", t):
            return dict(tool="完成")
        trace.append("任务校验 · 补齐明确要求的拆分")
    if x["metric"] not in ("销售额", "净销售额", "销量", "撤销金额"):
        return dict(tool="完成", note="此口径不能按商品直接相加，仅提供趋势。")
    options = ["商品环比", "商品同比"]
    if x["market"] == "全部":
        options += ["国家同比", "国家环比"]
    options = [o for o in options if row[2 if "同比" in o else 3] is not None]
    if not options:
        return dict(tool="完成", note="没有有效比较基期，停止拆分。")
    if x["q"].mode == "agent" and not (
        re.search("国家|商品|货号|地区|市场|地方|哪里", t) and re.search("同比|环比", t)
    ):
        out, sec = infer(
            "选择最匹配的工具。地理问题（来自哪里、哪些地方、市场、地区）按国家汇总。货号、品项、SKU 按商品汇总。去年选同比，上月选环比。",
            t + "。已查到 [月份,数值,同比,环比] " + str(row),
            options,
        )
        trace.append(f"Qwen3 根据结果选工具 · {out} · {sec} 秒")
    else:
        out = options[0]
    dim = (
        "国家"
        if re.search("国家|市场|地区|地域|地方|哪里|哪儿", t)
        else "商品"
        if re.search("商品|货号|品项|SKU", t, re.I)
        else out[:2]
    )
    how = (
        "同比"
        if re.search("同比|去年", t)
        else "环比"
        if re.search("环比|上月", t)
        else out[2:]
    )
    if dim + how not in options:
        return dict(
            tool="完成",
            note="指定基期或维度不可用，未替换为其他比较方式。",
            trace=trace,
        )
    if dim + how != out:
        trace.append("按明确范围校验 · " + dim + how)
    return dict(tool=dim, compare=-12 if how == "同比" else -1, trace=trace)


def drill(x):
    metric = x["metric"]
    m = x["b"]
    before = shift(m, x["compare"])
    col = "market" if x["tool"] == "国家" else "sku"
    expr = {
        "销售额": "(1-cancel)*pence",
        "净销售额": "(1-2*cancel)*pence",
        "撤销金额": "cancel*pence",
        "销量": "(1-cancel)*qty",
    }[metric]
    where = "" if x["market"] == "全部" else " AND market=?"
    sql = f"""SELECT {col}, SUM((CASE WHEN ts>=? THEN 1 ELSE -1 END)*{expr}) delta
FROM detail WHERE ((ts>=? AND ts<?) OR (ts>=? AND ts<?)){where} GROUP BY 1"""
    args = [m, before, shift(before, 1), m, shift(m, 1)] + (
        [x["market"]] if where else []
    )
    raw = query(sql, args)
    unit = 1 if metric == "销量" else 100
    target = sum(
        query(
            "SELECT " + METRICS[metric] + " FROM monthly WHERE m=?" + where,
            [m] + args[5:],
        )[0]
    ) - sum(
        query(
            "SELECT " + METRICS[metric] + " FROM monthly WHERE m=?" + where,
            [before] + args[5:],
        )[0]
    )
    if abs(sum(v for _, v in raw) / unit - target) > 0.001:
        raise ValueError("分项合计与总体变化不符，已停止输出。")
    sign = 1 if re.search("拖累|下降|减少|下滑", x["q"].text) else -1
    top = [
        [k, v / unit] for k, v in sorted(raw, key=lambda z: (sign * z[1], z[0]))[:10]
    ]
    return dict(
        breakdown=top,
        trace=x["trace"] + [f"按{x['tool']}拆解并核对合计 · {len(raw)} 组"],
        sql=x["sql"] + [[sql, args]],
        note=f"{m} 对比 {before}，全部分项合计变化 {target:,.2f}。展示变化额"
        + ("最小" if sign == 1 else "最大")
        + "的十项，代表数值贡献，无法证明原因。",
    )


g = StateGraph(S)
for fn in [calendar, planner, rollup, observe, drill]:
    g.add_node(fn.__name__, fn)
for a, b in [
    (START, "calendar"),
    ("calendar", "planner"),
    ("planner", "rollup"),
    ("rollup", "observe"),
    ("drill", END),
]:
    g.add_edge(a, b)
g.add_conditional_edges("observe", lambda x: END if x["tool"] == "完成" else "drill")
flow = g.compile()


def ask(q: Ask):
    start = time.monotonic()
    try:
        r = flow.invoke(dict(q=q))
        r.pop("q", None)
        return dict(**r, ms=round((time.monotonic() - start) * 1000))
    except (ValueError, sqlite3.Error, brain.InferenceError) as e:
        return dict(error=str(e)[:160])


def bind(app):
    app.post("/trends")(ask)

    @app.get("/trends")
    def page():
        return FileResponse(ROOT / "trends.html")
