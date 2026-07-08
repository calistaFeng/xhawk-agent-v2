"""Inventory Agent (库存通) runtime module.

库存通是 xHawk 认知层的库存诊断专家 Agent。本包只放库存通自身的报告组装、
Schema、校验 API 和 Prompt，不承载 L1-L5 诊断计算或数据访问实现——那部分
逻辑保持在 `app/services/diagnostics.py`（DiagnosisService）零改动。
"""
