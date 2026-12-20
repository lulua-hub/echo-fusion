"""Read only selected columns into an isolated in-memory ledger. No raw files stored."""

import base64
import csv
import io
import re
import zipfile
from datetime import date, datetime
from decimal import Decimal

from python_calamine import CalamineWorkbook

FIELDS = {
    "id": "子订单编号|子订单号|订单编号|订单号|订单id|订单sn|订单编码|order_id|order_sn|tid",
    "day": "付款时间|支付时间|支付成功时间|付款日期|订单支付时间|买家付款时间|成交时间|pay_time|日期",
    "item": "商品名称|商品标题|宝贝标题|商品名|商品|商品信息|商品简称|product_name",
    "sku": "商家编码|商家sku编码|商家货号|货号|sku编码|sku|商品编码",
    "paid": "子订单实付金额|买家实付金额|实付金额|订单实付金额|买家实付|支付金额|实付|pay_amount",
    "refund": "已成功退款金额|成功退款金额|退款成功金额|已退款金额|退款金额|实际退款金额|退款总额",
    "rid": "退款编号|售后单号|售后编号|退款单号|退款id",
    "cost": "单位成本|成本单价|进货单价|单件成本|采购单价",
    "qty": "购买数量|商品数量|数量|件数|商品件数",
    "fee": "总费用|其他费用|费用合计|平台及履约费用|费用",
    "reason": "退款原因|售后原因|原因",
    "status": "订单状态|交易状态|售后状态|退款状态|状态",
}
LABELS = dict(
    zip(
        FIELDS,
        "订单或子单号 付款时间 商品名称 商家货号 实付金额 成功退款额 退款单号 单件成本 数量 该行总费用 退款原因 状态".split(),
    )
)
TYPES = {
    "订单": [
        "id",
        "day",
        "item",
        "paid",
        "sku",
        "qty",
        "refund",
        "cost",
        "fee",
        "reason",
        "status",
    ],
    "退款": ["id", "rid", "refund", "reason", "status"],
    "成本": ["sku", "cost"],
}
REQUIRED = {
    "订单": ["id", "day", "item", "paid"],
    "退款": ["id", "rid", "refund"],
    "成本": ["sku", "cost"],
}


def clean(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip().lstrip("'").strip()


def key(v):
    return re.sub(r"\s|[（(](人民币)?[分元¥￥][）)]", "", clean(v)).lower()


def mapping(head):
    keys = [key(v) for v in head]
    out = {}
    for field, names in FIELDS.items():
        for name in names.split("|"):
            if keys.count(name) == 1:
                out[field] = keys.index(name)
                break
    return out


def read(spec):
    try:
        raw = base64.b64decode(spec["data"], validate=True)
    except Exception:
        raise ValueError("文件内容无效")
    if not raw or len(raw) > 20 * 1024**2:
        raise ValueError("每个文件限 20 MB 且不能为空")
    name = spec["name"].lower()
    sheets = []
    if name.endswith(".csv"):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeError:
            try:
                text = raw.decode("gb18030")
            except UnicodeError:
                raise ValueError("请将 CSV 另存为 UTF-8 或 GBK")
        rows = csv.reader(
            io.StringIO(text),
            delimiter="\t" if text[:4096].count("\t") > text[:4096].count(",") else ",",
        )
    elif name.endswith((".xlsx", ".xls")):
        try:
            if name.endswith(".xlsx"):
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    if sum(i.file_size for i in z.infolist()) > 160 * 1024**2:
                        raise ValueError()
            wb = CalamineWorkbook.from_filelike(io.BytesIO(raw))
            sheets = wb.sheet_names
            sh = wb.get_sheet_by_index(int(spec.get("sheet", 0)))
            if sh.height > 150030 or sh.width > 256 or sh.height * sh.width > 3500000:
                raise ValueError()
            if sh.height == 0:
                rows = iter([["空工作表，请切换"]])
            else:
                rows = sh.iter_rows()
        except Exception:
            raise ValueError("工作簿损坏、加密或过大。请按月拆分，或另存 CSV。")
    else:
        raise ValueError("请使用 .xlsx、.xls 或 .csv")
    import itertools

    first = list(itertools.islice(rows, 25))
    if not first:
        raise ValueError("没有可读数据")
    start = int(spec.get("header", 0)) - 1
    if start < 0:
        start = max(range(len(first)), key=lambda i: len(mapping(first[i])))
    if start >= len(first):
        raise ValueError("表头不在前 25 行")
    heads = [clean(x) for x in first[start]]
    if not 1 <= len(heads) <= 256:
        raise ValueError("表头列数应在 1 到 256 之间")
    return dict(
        heads=heads, sheets=sheets, header=start + 1, map=mapping(heads)
    ), itertools.chain(first[start + 1 :], rows)


def money(v, unit):
    raw = clean(v).replace("¥", "").replace("￥", "").replace("元", "")
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", raw):
        raise ValueError("金额缺失或格式不对，请用非负数")
    d = Decimal(raw.replace(",", "")) * (100 if unit == "元" else 1)
    if d > 10**12 or d != int(d):
        raise ValueError("金额超过范围或有不足 1 分的尾数")
    return int(d)


def code(v):
    x = clean(v)
    if (
        not x
        or re.fullmatch(r"[0-9.]+[eE][+-]?[0-9]+", x)
        or isinstance(v, (float, int))
        and len(x) > 15
    ):
        raise ValueError("编号为空或可能丢失精度，请从源头按文本导出")
    return x


def day(v):
    if isinstance(v, date):
        return v.isoformat()[:10]
    t = (
        clean(v)
        .replace("年", "-")
        .replace("月", "-")
        .replace("日", "")
        .replace("/", "-")
        .replace(".", "-")
    )
    try:
        if re.fullmatch("[0-9]{8}", t):
            return datetime.strptime(t, "%Y%m%d").date().isoformat()
        return datetime.strptime(re.split("[ T]", t)[0], "%Y-%m-%d").date().isoformat()
    except ValueError:
        raise ValueError("付款日期无法识别，请使用年-月-日")


def ingest(files):
    if not 1 <= len(files) <= 16:
        raise ValueError("请一次选择 1 至 16 张表")
    orders = {}
    costs = {}
    returns = {}
    audit = []
    notes = []
    seen = 0
    for j, f in enumerate(files, 1):
        meta, rows = read(f)
        kind = f["kind"]
        unit = f["unit"]
        platform = f["platform"].strip()
        shop = f["shop"].strip()
        if not platform or not shop or kind not in TYPES or unit not in ["元", "分"]:
            raise ValueError("请确认平台、店铺、类型和金额单位")
        m = {a: int(i) for a, i in f["map"].items() if a in TYPES[kind] and i != ""}
        if not set(REQUIRED[kind]) <= m.keys():
            raise ValueError(f"表 {j} 缺少必要字段")
        if (
            len(set(m.values())) != len(m)
            or min(m.values()) < 0
            or max(m.values()) >= len(meta["heads"])
        ):
            raise ValueError("列重复或越界，请重新映射")
        src = f"表{j}"
        ok = skip = duplicate = 0
        if kind == "订单" and "qty" not in m:
            notes.append(src + " 未映射数量，按每行 1 件计算。")
        if kind == "退款" and "status" not in m:
            notes.append(src + " 无状态列，按已成功退款导入。")
        for i, row in enumerate(rows, meta["header"] + 1):
            seen += 1
            if seen > 250000:
                raise ValueError("合计超过 25 万行，请按时间拆分")
            if not any(clean(v) for v in row):
                continue

            def get(k):
                return row[m[k]] if k in m and m[k] < len(row) else ""

            def optional(k):
                return money(get(k), unit) if clean(get(k)) else None

            try:
                state = clean(get("status"))
                if kind == "订单" and state in (
                    "待付款",
                    "待支付",
                    "等待买家付款",
                    "未付款",
                    "未支付",
                ):
                    skip += 1
                    continue
                if (
                    kind == "退款"
                    and "status" in m
                    and state
                    not in (
                        "退款成功",
                        "已退款",
                        "已完成",
                        "成功",
                        "退款完成",
                        "售后成功",
                        "退货退款成功",
                        "退款已完成",
                    )
                ):
                    if re.search(
                        "失败|关闭|取消|拒绝|处理中|待审核|退款中|申请中", state
                    ):
                        skip += 1
                        continue
                    raise ValueError("未知退款状态，请先筛选成功退款并取消映射状态")
                if kind == "成本":
                    k = (platform, shop, code(get("sku")))
                    v = money(get("cost"), unit)
                    target = costs
                else:
                    k = (platform, shop, code(get("id")))
                    if kind == "退款":
                        rid = code(get("rid"))
                        v = (k, money(get("refund"), unit), clean(get("reason"))[:90])
                        k = (platform, shop, rid)
                        target = returns
                    else:
                        qty = clean(get("qty")) if "qty" in m else "1"
                        if not qty.isdigit() or not 1 <= int(qty) <= 1000000:
                            raise ValueError("数量必须是正整数")
                        item = clean(get("item"))
                        if not item:
                            raise ValueError("商品为空")
                        v = dict(
                            platform=platform,
                            shop=shop,
                            id=k[2],
                            item=item[:160],
                            sku=code(get("sku")) if clean(get("sku")) else "",
                            qty=int(qty),
                            day=day(get("day")),
                            paid=money(get("paid"), unit),
                            refund=optional("refund"),
                            cost=optional("cost"),
                            fee=optional("fee"),
                            reason=clean(get("reason"))[:90],
                        )
                        if not v["paid"] and state in ("已取消", "交易关闭", "已关闭"):
                            skip += 1
                            continue
                        target = orders
                if k in target:
                    if target[k][0] != v:
                        raise ValueError(
                            "编号重复但内容冲突，请使用子订单号或检查重叠导出"
                        )
                    duplicate += 1
                    continue
                target[k] = (v, f"{src}·{i}")
                ok += 1
            except ValueError as e:
                raise ValueError(f"{src} 第 {i} 行 · {e}") from e
        audit.append(
            dict(
                source=src,
                platform=platform,
                shop=shop,
                kind=kind,
                ok=ok,
                skip=skip,
                duplicates=duplicate,
            )
        )
    if not orders:
        raise ValueError("没有有效订单。请一并选择订单报表。")
    byshop = {(k[0], k[1]) for k in returns}
    missing = {(k[0], k[1]) for k in costs} - {k[:2] for k in orders}
    if missing:
        raise ValueError("成本表的店铺没有对应订单，请核对平台和店铺名称")
    for k, (v, src) in orders.items():
        cost = costs.get((*k[:2], v["sku"]))
        if cost and v["cost"] is not None and cost[0] != v["cost"]:
            raise ValueError(src + " 单价与成本表冲突")
        if cost:
            v["cost"] = cost[0]
            v["costSource"] = cost[1]
        v.update(source=src, refundSources=[], embedded=v["refund"])
        if k[:2] in byshop:
            v["refund"] = 0
    for (k, amt, why), src in returns.values():
        if k not in orders:
            raise ValueError(
                src + " 退款找不到对应订单，请补齐历史订单、核对店铺和编号"
            )
        o = orders[k][0]
        o["refund"] += amt
        o["refundSources"].append(src)
        if why:
            o["reason"] = (
                why
                if not o["reason"]
                else o["reason"]
                if why == o["reason"]
                else "多个原因"
            )
    out = []
    for k, (v, src) in orders.items():
        if (
            k[:2] in byshop
            and v["embedded"] is not None
            and v["embedded"] != v["refund"]
        ):
            raise ValueError(
                src + " 内嵌退款额与退款表合计不符，请核实后只保留一个来源"
            )
        if (v["refund"] or 0) > v["paid"]:
            raise ValueError(src + " 成功退款高于实付，需检查口径")
        if v["cost"] is not None:
            v["cost"] *= v["qty"]
        out.append(v)
    for field, label in [("refund", "成功退款"), ("cost", "成本"), ("fee", "费用")]:
        n = sum(o[field] is None for o in out)
        if n:
            notes.append(f"{n} 行缺少{label}，涉及这些行的相关指标不计算。")
    if byshop:
        notes.append(
            "退款按原单付款日归属。仅在退款表完整时，未匹配的订单才可视作零退款。"
        )
    return out, audit, notes
