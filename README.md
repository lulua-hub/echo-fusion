# EchoFusion 回声

本地电商报表分析工具。导入 Excel 或 CSV 后，可以按平台、店铺和商品核对实付、退款及净收，也可以用自然语言查询数据、查看 SQL 和原始订单。

![导入五份模拟报表，在抖音和淘宝之间切换查询，查看计算依据与退款子单](docs/images/demo.gif)

[经营概览](docs/images/overview.png) · [连续追问](docs/images/analysis.png) · [SQL 明细](docs/images/sql.png) · [退款子单](docs/images/refunds.png) · [操作演示原图](docs/images/demo.gif)

## 快速开始

使用 Python 3.12。默认加载模拟账本，无需下载大模型。

```bash
git clone https://github.com/lulua-hub/echo-fusion.git
cd echo-fusion
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python server.py
```

服务启动后，在同一台电脑的浏览器输入 `http://127.0.0.1:8778/`。Windows、Docker 和可选的本地 Qwen 配置见[运行指南](docs/guide.md)。

## 数据导入

在「数据管理」中一次选齐同一批报表，为同一家店的文件填写相同的店名。支持 XLSX、XLS 和 CSV。导入前请删除姓名、电话、地址和备注。账本保存在内存中，刷新页面后需重新导入。

| 报表 | 字段与口径 | 示例 |
| --- | --- | --- |
| 订单 | 子单号、付款时间、商品名称、实付金额。每个子单一行，整单金额需先分摊 | [淘宝订单](samples/淘宝订单.csv) |
| 退款 | 可填在订单行，也可按子单号关联成功退款明细。退款计入原订单付款月 | [抖音退款](samples/抖音退款.csv) |
| 成本 | 按商家货号匹配单件采购成本 | [抖音成本](samples/抖音成本.csv) |

[完整示例数据](samples/)包括淘宝和抖音两家模拟店铺。演示中使用的淘宝订单另存为 XLSX，仓库提供同一份数据的 CSV 版本。

## 查询示例

选中 2026 年 4 月，打开「问数据」并勾选快速模式。依次输入以下两句。

```text
抖音棉质短袖贡献余额
换成淘宝呢
```

第二次查询保留商品和月份，只切换平台。两次结果分别为 630 元和 1,620 元。贡献余额按实付减去退款、商品成本和费用计算。可在「分析记录」里展开「计算依据」核对 SQL 和参数。

## 技术实现

[LangGraph 工作流](planner.py)负责解析查询范围、选择指标和分组。[查询模块](ledger.py)将受限的查询条件编译为参数化 SQL，在只读 SQLite 连接中执行。[核对模块](diagnosis.py)用 Python 独立汇总同一批明细。详见[工作流图](docs/architecture.md)。

## 测试

| 测试集 | 结果 | 范围 |
| --- | ---: | --- |
| 商家账本 | 32/32 | 导入、去重、退款、成本及查询 |
| 历史交易模块 | 8/8 | 可选的 UCI 零售数据模块 |
| [模拟账本查询](bench/Fusion.json) | 48/48 | 16 种问法 × 3 份账本，关闭模型 |

[测试命令和版本对照](EVALUATION.md)

## 已知问题

平台导出格式尚未用真实商家报表逐一验证。SQL 和 Python 共用导入后的数据，漏导文件或映射错列时，两边的计算结果仍可能一致。

## License

代码采用 [MIT](LICENSE)。第三方数据与模型见 [NOTICE](NOTICE.md)。
