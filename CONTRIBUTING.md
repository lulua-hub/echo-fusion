# 参与回声

建议 Python 3.12。激活虚拟环境后执行以下命令。

~~~bash
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests -v
python bench/merchant.py . verification.json
~~~

新增指标请给出单位、可加性、缺失处理、预期数值和对照数据。新增表头请附最小合成样例，覆盖重复导出、未知状态或退款拆分。模型相关变更请区分真实模型调用、模拟调用和规则路径。

页面测试见[评测报告](EVALUATION.md)。报告问题时请提供复现步骤、预期、实际结果及运行环境，不上传真实订单、手机号、环境配置、模型或数据库。安全问题请先私下向维护者反馈。
