# xHawk 全流程执行追踪使用指南

## 1. 能力边界

执行追踪面向开发和测试人员，用一个 `trace_id` 串联 Dify 编排、FastAPI 工具、语义计划、审计 nGQL、NebulaGraph 结果和最终聚合。

- 只支持运行完成后回放，不提供实时推送。
- Trace 写入失败不会改变业务 API 返回。
- Trace 数据写入 PostgreSQL `telemetry` schema，不参与在线诊断事实查询。
- 页面与 JSON 导出只展示脱敏、受大小限制的数据。
- 不记录模型隐藏思维链，不提供自由 SQL/nGQL 或工具重放入口。

## 2. 初始化 Trace 表

从 `xhawk` 目录执行。已有 PostgreSQL 数据卷只需要单独执行新增 DDL：

```powershell
Get-Content -Raw -Encoding UTF8 db/init/002_create_trace_tables.sql |
  docker exec -i xhwak-postgres psql -U xhwak -d xhwak_db
```

检查表：

```powershell
docker exec xhwak-postgres psql -U xhwak -d xhwak_db -c "\dt telemetry.*"
```

应看到：

```text
telemetry.trace_runs
telemetry.trace_events
```

新建 Docker 数据卷时，`db/init/001_create_tables.sql` 和 `002_create_trace_tables.sql` 会按顺序自动执行。

## 3. 启动 Trace API 与追踪台

```powershell
$env:TRACE_ENABLED="true"
$env:TRACE_UI_ENABLED="true"
$env:TRACE_RETENTION_DAYS="30"
$env:TRACE_MAX_PAYLOAD_BYTES="262144"
$env:TRACE_PREVIEW_ROWS="100"
$env:TRACE_UI_BASE_URL="http://127.0.0.1:8010/internal/traces"

uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

打开：

```text
http://127.0.0.1:8010/internal/traces
```

本地开发可以保持 `TRACE_WRITE_TOKEN` 和 `TRACE_READ_TOKEN` 为空。非 loopback 或共享环境必须配置不同的写入与读取 Token：

```powershell
$env:TRACE_WRITE_TOKEN="replace-with-write-token"
$env:TRACE_READ_TOKEN="replace-with-read-token"
```

Dify 自定义工具 Provider 需要同步配置固定请求头：

```text
X-Trace-Token: <TRACE_WRITE_TOKEN>
```

追踪台右上角输入 `TRACE_READ_TOKEN`，Token 只保存在浏览器 `sessionStorage`。

## 4. Dify 接入

按以下顺序更新：

1. 在 Dify 自定义工具 Provider 重新导入 `openapi-tools.yaml`。
2. 确认新增工具 `initialize_workflow_trace` 和 `complete_workflow_trace`。
3. 导入活动模板 `dify/templates/xHawk Starship + Inventory Agent Registry Enterprise.yml`。
4. 重新绑定 Knowledge Retrieval 数据集和模型配置。
5. 确认 `Context Pack Builder` 输出 `trace_id`。
6. 确认 `Trace Initializer - record user query` 位于 Planning 前，并传入 `sys.query`。
7. 确认 DAG Compiler、库存通、补给通内部 L4/L5、聚合校验都传入同一个 `trace_id`。
8. 确认 Finalizer 归档 `scheduler_status`、`scheduler_waves`、`agent_task_results`、`blocked_tasks` 和 `scheduler_errors`。
9. 确认 `Trace Finalizer - completed replay` 与 `Final Answer` 从聚合校验节点并行执行，并使用 default-value 错误策略和两次重试。

Final Answer 会附带：

- Trace ID；
- 参与 Agent；
- 调用能力；
- `http://127.0.0.1:8010/internal/traces/<trace_id>` 详情链接。

## 5. Trace API 快速验证

创建运行：

```powershell
$traceId = "tr_manual_$([guid]::NewGuid().ToString('N'))"
$headers = @{ "X-Trace-Token" = $env:TRACE_WRITE_TOKEN }
$body = @{
  trace_id = $traceId
  tenant_id = "T001"
  user_query = "查看水果品类库存结构"
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8010/api/v1/traces/runs `
  -Headers $headers -ContentType "application/json" -Body $body
```

调用语义查询并透传 Trace ID：

```powershell
$toolHeaders = @{ "X-Trace-ID" = $traceId }
$queryBody = @{
  user_query = "水果品类库存有点高，帮我看结构性失衡"
  category_id = "CAT-FRUIT"
} | ConvertTo-Json

Invoke-RestMethod -Method Post `
  -Uri http://127.0.0.1:8010/api/v1/graph/semantic/query `
  -Headers $toolHeaders -ContentType "application/json" -Body $queryBody
```

查询详情：

```powershell
$readHeaders = @{ "X-Trace-Token" = $env:TRACE_READ_TOKEN }
Invoke-RestMethod -Method Get `
  -Uri "http://127.0.0.1:8010/api/v1/traces/$traceId" `
  -Headers $readHeaders
```

## 6. 追踪台信息结构

- 运行列表：按状态、Trace ID 和用户问题过滤。
- 左栏：阶段时间线、来源、状态和耗时。
- 中栏：事件概览、输入、输出、证据、审计 nGQL 和脱敏 JSON。
- 右栏：意图、Agent、工具、关键证据、证据缺口和 Dify run ID。
- 详情页默认定位第一个错误事件；没有错误时定位第一个事件。

运行状态：

| 状态                 | 含义                                            |
| -------------------- | ----------------------------------------------- |
| `COMPLETED`        | 必需阶段成功，回答与证据链完整。                |
| `PARTIAL`          | 有可用结论，但存在告警、非关键失败或证据缺口。  |
| `FAILED`           | 关键阶段失败且没有可信最终回答。                |
| `TRACE_INCOMPLETE` | 业务可能成功，但 Trace 事件缺失或没有完成标记。 |

## 7. 数据保留

手动清理超过默认保留期的运行：

```powershell
python scripts/cleanup_traces.py
```

指定保留 14 天：

```powershell
python scripts/cleanup_traces.py --retention-days 14
```

生产或共享测试环境应由任务调度器每天执行一次清理命令。

## 8. 验收

```powershell
pytest tests/test_tracing_service.py tests/test_trace_instrumentation.py tests/test_trace_openapi_contract.py tests/test_dify_starship_workflow_dsl.py -q
ruff check .
mypy .
```

验收一轮 Dify 问题时，应能在详情页看到：

```text
意图识别 -> 任务规划 -> 规划校验 -> 专业 Agent
-> 工具/语义计划 -> 审计 nGQL -> 图谱结果
-> 聚合 -> 聚合校验 -> 最终回答
```
