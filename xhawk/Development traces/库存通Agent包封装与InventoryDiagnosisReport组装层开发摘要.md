# 库存通 Agent 包封装与 InventoryDiagnosisReport 组装层开发摘要

## 背景

`认知层Agent设计-库存诊断与预测双Agent协作.md`（§4.2）定义了 `InventoryDiagnosisReport` 混合报告 schema，但库存通此前只有 `DiagnosisService`（`app/services/diagnostics.py`，L1-L5 计算逻辑成熟，本次零改动）加普通 FastAPI 路由，缺少对应的 Agent 包去承载"把 L1-L3 诊断结果组装成 `InventoryDiagnosisReport` 信封 + 校验"。这是用户所说"库存通不成熟"的具体所指——不是诊断计算逻辑有问题，是缺少 Agent 封装层（镜像 `starship_agent/` 的模板结构）。

采用方案 B：结构化组装（skeleton 拼装）放在 FastAPI，可 pytest 覆盖；只有 `narrative`（自然语言解读）留给 Dify LLM 节点生成，`assemble_inventory_report` 不做业务规则判断，只做字段搬运。

## 实现内容

- `app/schemas/common.py` 新增 `ReportScope`（跨 Agent 报告共用的诊断范围描述，后续 `forecast_agent`/`cognition_agent` 包会复用，放共享位置避免包间交叉依赖），并同步导出到 `app/schemas/__init__.py`。
- 新增 `inventory_agent/` 独立模块（镜像 `starship_agent/` 目录模板）：
  - `schemas/report.py`：`InventoryNarrative`、`InventoryDiagnosisReport`、`AssembleReportRequest`、`ValidateReportRequest`、`ValidateReportResponse`。刻意不放进 `app/schemas/diagnosis.py`，避免污染 L1-L5 工具契约。
  - `services/assemble.py`：`assemble_inventory_report` 纯函数，从 `L1/L2/L3DiagnosisResponse` 组装 `InventoryDiagnosisReport` 骨架（`narrative=None`）；`diagnosis_level` 取最深层级（L3 > L2 > L1），`status`/`severity` 优先取更具体的下钻层级；不调用 repository，不做业务判断。
  - `api/router.py`：`POST /api/v1/agent/inventory/assemble-report`（组装骨架）与 `POST /api/v1/agent/inventory/validate-report`（校验 Dify 填完 narrative 后的最终报告，`narrative` 缺失只给 warning 不算 error）。
  - `prompts/narrative_system.md`：库存通叙事生成 System Prompt，规定硬边界（不得编造风险事件、不得反驳 status/severity、动作建议不能描述成已执行）。
  - `README.md`：模块边界、组装+校验五步流程、非职责列表。
- `app/main.py` 挂载 `inventory_agent` 路由。
- `pyproject.toml` 注册 `xhawk.inventory_agent` 及其子包，`prompts/*.md` 纳入 package-data。
- `openapi-tools.yaml` 补充 `assemble_inventory_report`、`validate_inventory_report` 两个 operationId，沿用现有 `validate_skill_output` 条目的松类型约定（`l1`/`l2`/`l3`/`report` 用 `additionalProperties: true`，不深度镜像 Pydantic 模型）。
- 新增 `tests/test_inventory_agent.py`：14 个测试，覆盖 `assemble_inventory_report` 的层级选择/字段搬运/异常路径，以及两个端点的正常、校验失败、warning 场景。

## 关键边界

- `DiagnosisService`/`method_provider.py`/`RuleResolver` 内部逻辑零改动，本次只加组装/校验层。
- `inventory_agent` 不做任务拆解或冲突消解（那是星航者职责，库存通是叶子专家 Agent）。
- 不直接提交调拨、促销、采购变更等动作；不直接访问 PostgreSQL/NebulaGraph。
- 未新建 `skills/` 子目录（YAGNI，库存通不需要编排类技能）。
- 未涉及 `CognitionReport`/汇聚 Agent 实现和 Dify DSL 画布改动，留待后续独立设计。

## 验证结果

```bash
python -m pytest xhawk/tests -v          # 66 passed
python -m ruff check xhawk/app xhawk/inventory_agent xhawk/tests   # All checks passed
python -m mypy xhawk/app xhawk/inventory_agent                     # Success: no issues found in 40 source files
python -m compileall -q xhawk/app xhawk/inventory_agent            # 通过
```
