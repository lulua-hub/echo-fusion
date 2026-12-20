import csv
import pathlib

base = pathlib.Path(__file__).resolve().parents[1] / "samples"


def save(name, rows):
    with open(base / (name + ".csv"), "w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows(rows)


for channel in ("淘宝", "抖音"):
    a = channel == "淘宝"
    orders = [
        (
            "订单编号,付款时间,宝贝标题,实付金额,商家编码,数量,费用合计,已退款金额"
            if a
            else "子订单号,支付时间,商品名称,买家实付金额,商家货号,件数,总费用"
        ).split(",")
    ]
    refunds = [["子订单号", "售后单号", "退款成功金额", "售后原因", "退款状态"]]
    for m, n in [("2025-04", 30), ("2026-03", 31), ("2026-04", 30)]:
        for i in range(1, n + 1):
            for sku, item, amt in [("T", "棉质短袖", 99), ("H", "帆布袋", 49)]:
                d = f"{m}-{i:02}"
                oid = d + sku
                orders.append([oid, d, item, amt, sku, 1, 5] + ([0] if a else []))
                if not a and sku == "T" and i <= (10 if m == "2026-04" else 1):
                    refunds.append(
                        [
                            oid,
                            "R" + oid,
                            99,
                            "尺码偏小" if i < 9 else "颜色差异",
                            "退款成功",
                        ]
                    )
    save(channel + "订单", orders)
    if not a:
        save(channel + "退款", refunds)
    save(channel + "成本", [["商家货号", "单件成本"], ["T", 40], ["H", 19]])
