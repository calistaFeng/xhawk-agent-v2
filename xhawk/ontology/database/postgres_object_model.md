# PostgreSQL 本体镜像模型

PostgreSQL 当前承担 MVP 阶段的本体对象镜像和事实数据样例承载职责，不直接替代 NebulaGraph。

## 当前核心表

| 表名 | 职责 | 后续图谱投影角色 |
| --- | --- | --- |
| `aquilair_object` | 通用对象表，使用 `object_type + pk_biz + payload` 承载 SKU、仓库、库存、采购、预测等对象 | 投影为 NebulaGraph Vertex |
| `object_link` | 对象关系表，描述对象之间的业务关系 | 投影为 NebulaGraph Edge |
| `risk_event` | 风险事件结果表 | 可投影为 `RiskEvent` |
| `action_recommendation` | 动作建议表 | 可投影为 `ActionRecommendation` |
| `sandbox_branch` | 沙箱分支表 | 投影时作为 `branch_id` / `branch_key` 上下文字段 |

## 与 NebulaGraph 的边界

PostgreSQL 镜像层适合保存可测试的业务对象样例、沙箱分支对象和接口 contract 数据。NebulaGraph 适合承载跨对象关系、路径追踪、风险传播和跨仓调拨拓扑。

后续投影链路建议为：

```text
湖仓/业务系统
  -> PostgreSQL aquilair_object / object_link 镜像
  -> 投影服务
  -> NebulaGraph Tag / Edge
  -> OntologyDataService / GraphReasoningService / InventoryGraphRelationService
  -> Agent 工具调用
```

## 字段约定

| 字段 | 建议类型 | 说明 |
| --- | --- | --- |
| `tenant_id` | `string` | 租户隔离字段，图谱同样保留 |
| `snapshot_id` | `string` | 数据快照版本，用于当前态和历史态隔离 |
| `branch_id` | `string` | 沙箱分支 ID；不要在 NebulaGraph 中使用 `int` |
| `pk_biz` | `string` | 业务自然键，是生成 VID 的基础 |
| `payload` | `jsonb` | 物理字段到本体属性的输入，不直接等于图谱 schema |
