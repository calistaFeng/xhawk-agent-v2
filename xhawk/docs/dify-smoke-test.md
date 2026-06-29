# Dify 工具 Smoke Test

本页用于在导入 Dify 前后验证 xHawk FastAPI 工具是否可用。验证目标不是比较完整 JSON，而是确认 Dify 依赖的关键字段稳定存在。

## 1. 启动服务

在仓库根目录运行：

```powershell
uvicorn xhawk.app.main:app --host 0.0.0.0 --port 8010 --reload
```

健康检查：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/health
```

成功判定：

- `status = ok`
- `repository_type = mock`
- `repository = MockGraphRepository`

## 2. 本机 curl 示例

### L1 全局诊断

```bash
curl -X POST http://127.0.0.1:8010/api/v1/diagnosis/l1 \
  -H "Content-Type: application/json" \
  -d "{\"warehouse_scope\":[]}"
```

成功判定：返回 `snapshot_id`、`status`、`top_categories`、`risk_events`。

### L2 品类诊断

```bash
curl -X POST http://127.0.0.1:8010/api/v1/diagnosis/l2 \
  -H "Content-Type: application/json" \
  -d "{\"category_id\":\"CAT-FRUIT\",\"warehouse_scope\":[]}"
```

成功判定：返回 `category.category_id = CAT-FRUIT`、`drill_down_skus`。

### L3 SKU 风险

```bash
curl -X POST http://127.0.0.1:8010/api/v1/diagnosis/l3 \
  -H "Content-Type: application/json" \
  -d "{\"category_id\":\"CAT-FRUIT\",\"sku_ids\":[],\"warehouse_scope\":[],\"scan_mode\":\"focused\"}"
```

成功判定：返回 `risk_events` 和 `action_recommendations`。

### L4 调拨建议

```bash
curl -X POST http://127.0.0.1:8010/api/v1/diagnosis/l4 \
  -H "Content-Type: application/json" \
  -d "{\"sku_ids\":[\"MAT-FR-005\"],\"warehouse_scope\":[],\"risk_event_ids\":[]}"
```

成功判定：返回 `transfer_plans`、`risk_events`、`action_recommendations`、`next_steps`。

### L5 批次效期

```bash
curl -X POST http://127.0.0.1:8010/api/v1/diagnosis/l5 \
  -H "Content-Type: application/json" \
  -d "{\"sku_ids\":[\"MAT-FR-005\"],\"warehouse_ids\":[],\"action_ids\":[]}"
```

成功判定：返回 `corrections`，其中至少有促销或清仓建议。

### 仿真

```bash
curl -X POST http://127.0.0.1:8010/api/v1/simulation/run \
  -H "Content-Type: application/json" \
  -d "{\"scenario_type\":\"combined\",\"sku_ids\":[\"MAT-FR-005\"],\"warehouse_scope\":[],\"assumptions\":{\"horizon_days\":7,\"discount\":0.7}}"
```

成功判定：返回 `comparison_table`，长度为 3。

### 提交动作

```bash
curl -X POST http://127.0.0.1:8010/api/v1/actions/submit \
  -H "Content-Type: application/json" \
  -d "{\"action_ids\":[\"ACT-001\",\"ACT-002\"],\"actions\":[],\"approver\":\"demo-user\",\"note\":\"MVP smoke test\"}"
```

成功判定：返回 `submitted_count = 2`，且 `action_receipts[].status = SUBMITTED`。

## 3. 自动验证脚本

也可以运行：

```powershell
cd d:\documents\csv-cleaner-cli\xhawk
python -m pytest tests -v
python -m compileall -q app
powershell -ExecutionPolicy Bypass -File scripts\smoke_dify_tools.ps1
```

如果服务未启动，脚本会提示先启动 FastAPI。

## 4. Dify 导入后检查

在 Dify 导入 `openapi-tools.yaml` 后，确认工具列表包含：

```text
latest_snapshot
diagnose_l1
diagnose_l2
diagnose_l3
diagnose_l4
diagnose_l5
run_simulation
submit_actions
```

如果 Dify 在 Docker 中运行，`servers.url` 应使用：

```text
http://host.docker.internal:8010
```

如果 Dify 在本机直接运行，`servers.url` 应改为：http://127.0.0.1
