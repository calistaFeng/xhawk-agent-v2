"""库存通报告组装服务。

只做"结构化字段搬运"（对应 A 路线：不做业务规则判断）——所有诊断口径、
阈值和规则判断都发生在 `app.services.diagnostics.DiagnosisService` 和
`RuleResolver` 里，这里只是把已经算好的 L1-L3DiagnosisResponse 拼装成
`InventoryDiagnosisReport` 信封，narrative 留空给 Dify LLM 填充。
"""

from .assemble import assemble_inventory_report

__all__ = ["assemble_inventory_report"]
