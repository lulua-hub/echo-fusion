# EchoFusion 技术架构

## 从报表到可核验的回答

~~~mermaid
flowchart TD
  Browser["本机浏览器"] --> Import["报表预览与列映射"]
  Import --> Parse["ingest.py · 去重、单位、退款与成本核对"]
  Parse --> Lines["标准子单明细"]
  Lines --> DB[("ledger.py · 只读内存 SQLite")]
  Lines --> Python["diagnosis.py · Python 独立汇总"]
  Browser --> Resolve["问题和上轮范围 → Intent"]
  Resolve --> Total["编译参数化 SQL，查询两期"]
  DB --> Total
  Total --> Gate{"基期与字段齐全？"}
  Gate -->|否| Verify["核对总账与可加分项"]
  Gate -->|是| Plan["按指定范围或差额选择工具"]
  Plan --> Group["按平台、店铺或商品汇总"]
  Group --> Need{"需要查退款？"}
  Need -->|是| Reason["统计退款原因"] --> Verify
  Need -->|否| Verify
  Python --> Verify
  Verify --> Output["数值、依据、可追查原单"]
~~~

## 哪些步骤由模型负责

- [planner.py](../planner.py) 使用 LangGraph 编排 resolve、total、observe、groups、reasons 和 verify。用户明确提出的指标与分组优先。信息不足时，可选本地模型在预定义菜单中识别指标，或依据两期差额选择下钻层级。模型失败有规则回退。快速模式不调用模型。
- [ledger.py](../ledger.py) 将受限意图转换成 SQL。指标来自表达式白名单，筛选值绑定参数，连接开启 query_only，并设查询时间限制。模型无法向数据库传入任意语句。
- [ingest.py](../ingest.py) 先按平台、店铺、子单号聚合售后，再按清洗后的行号关联 orders、returns 与 expenses。所有金额按分保存，避免一笔订单因多笔退款发生重复计数。
- [diagnosis.py](../diagnosis.py) 直接从同一批清洗后的行计算总账，用于核对 SQL。两条路径共享输入，无法发现商家漏导、列映射错误等共同偏差。比率和单均值不可按分组直接相加。
- [server.py](../server.py) 通过随机令牌隔离内存账本。每个账本最多缓存 8 份汇总及 6 份行数不超过 1 万的 SQL 结果。更换账本后重新建表。上轮分析范围由网页回传，刷新页面会丢失上下文。

## 第二条执行路径

[trends6.py](../trends6.py) 在配置 ECHO_UCI 后启用。它查询 [UCI Online Retail II](https://doi.org/10.24432/C5CG6D) 的独立只读数据库，支持月份、国家和货号分析。英国信用单按开票时间归属，与商家端按付款月归属的退款口径不同，不能合并计算。

[回到工作台](../README.md) · [运行手册](guide.md) · [评测报告](../EVALUATION.md)
