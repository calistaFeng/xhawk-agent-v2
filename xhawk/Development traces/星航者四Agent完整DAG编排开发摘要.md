# 星航者四 Agent 完整 DAG 编排开发摘要

日期：2026-07-14

## 开发目标

将库存通、远见者、采购通、补给通从固定串行画布改为 TaskPlan 驱动的完整 DAG：星航者只选择相关 Agent，没有依赖的 Agent 同波并行，只有 `depends_on` 明确声明时才形成后续波次。

## 核心实现

- 正式模板统一为 `dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml`，移除旧下划线活动模板和临时“直接回复 2”节点。
- `TaskPlan DAG Compiler` 校验任务唯一性、每 Agent 一个顶层 Subtask、依赖存在性、自依赖和循环依赖，并生成最多四层拓扑波次。
- `DAG Wave Iteration` 顺序遍历波次；库存通、远见者、采购通、补给通通过四个 Ready Gate 在同一波次并行执行。
- 库存通保持 Dify Agent 节点，内部唯一事实工具为 `inventory_analyze`。
- 补给通升级为 Dify Agent 节点，在白名单内自主规划 `diagnose_l4` 和 `diagnose_l5`。
- 远见者和采购通当前仍为 `handoff_only` 证据缺口分支，不编造未接入工具事实。
- Wave Join 统一生成 `AgentTaskResult`，传播 `SUCCESS`、`PARTIAL`、`FAILED`、`BLOCKED`，独立分支不被单点失败中止。
- 新增 UTF-8 幂等生成脚本 `scripts/build_starship_dag_dsl.py`，避免手工改写导出 YAML 造成节点 ID、变量引用或中文编码漂移。

## 追踪增强

- `openapi-tools.yaml` 暴露 `initialize_workflow_trace`，在 Planning 前写入 `trace_id`、Dify run ID 和用户原问题。
- Finalizer 新增 `scheduler_status`、`scheduler_waves`、`agent_task_results`、`blocked_tasks`、`scheduler_errors`。
- AgentTaskResult 优先生成新的 DAG 追踪事件；旧 Finalizer 字段继续兼容。
- 所有专业 Agent 和内部工具必须复用 Context Pack Builder 生成的同一个 Trace ID。

## 验证

- DSL 解析后包含 42 个节点、47 条边，所有 Edge 闭合，无悬空模板引用，无 `????` 中文损坏。
- 生成脚本重复运行前后 SHA256 均为 `61FCEF9088CFADE8C37AA17FB1E8CA836B2600D57A9250285BA2792D91173E7C`，确认幂等。
- DAG/Trace 聚焦测试覆盖：库存通与补给通同波并行、四层依赖链、循环依赖拒绝、失败依赖阻断、Trace 早期初始化和扩展 Finalizer。
- 完整验证结果：`pytest -q` 为 `115 passed`，`ruff check .` 通过，`mypy .` 检查 124 个源文件无问题，`git diff --check` 无空白错误。
- 使用当前运行中的 Dify API 容器执行原生只读校验：Graph 结构合法，41 个可注册节点全部通过对应节点 Schema；`iteration-start` 是 Iteration 内部结构节点，不属于独立注册节点类型。
- 使用临时 Trace 开关服务验证示例问题“水蜜桃库存高，能不能调拨并处理临期批次？”：规划前成功记录原问题，Finalizer 复用同一 Trace ID，落库 9 个事件，最终状态为 `PARTIAL`；临时 8011 服务验证后已停止，现有 8010 服务未变更。

## 运行提示

- 当前 8010 进程启动时未开启 Trace，`/api/v1/traces` 和 `/internal/traces` 返回 404；在 Dify 现场联调前需按 `docs/service-startup-cheatsheet.md` 设置 `TRACE_ENABLED=true`、`TRACE_UI_ENABLED=true` 后重启该 FastAPI 进程。
- 本阶段只对正式 DSL 做 Dify 容器原生只读校验，没有自动覆盖 Dify 页面中的现有应用；需将正式模板重新导入或覆盖到目标应用后再进行画布端端到端运行。
