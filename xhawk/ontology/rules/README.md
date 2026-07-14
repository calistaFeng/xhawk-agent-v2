# 规则中心说明

`ontology/rules/` 是 xHawk 的本体规则中心代码目录，负责把库存通和后续 Agent 使用的规则资产集中治理。

## 当前职责

- 定义规则领域模型：`OntologyRule`、`RuleMatch`。
- 定义规则源协议：`RuleSource`。
- 提供 JSON 规则源：`JsonRuleSource`。
- 提供 NebulaGraph 规则源：`GraphRuleSource`。
- 提供内存解析中心：`RuleResolver`。
- 固定规则覆盖优先级：`SKU > CATEGORY > GLOBAL > default`。

## 运行边界

诊断服务和计算服务直接通过 `ontology.rules.RuleResolver` 使用规则，不再保留 `app.rule_resolver` 兼容门面。

这样做的目的是：

- 当前默认继续读取 `app/rules/default_ontology_rules.json`，保持测试和运行稳定。
- 设置环境变量 `RULE_SOURCE=nebula` 或 `RULE_SOURCE=graph` 后，应用启动会通过 `NebulaGraphQueryRepository.from_settings()` 真实连接 NebulaGraph，并由 `GraphRuleSource` 从 `OntologyRule` Tag 加载规则。
- 单元测试中的 fake query 只用于隔离外部数据库；生产环境不能依赖 fake 数据。
- `MethodProvider` 和 L1-L3 诊断逻辑只依赖 `ontology.rules.RuleResolver`，不需要关心规则来自 JSON、数据库还是图谱。

## 规则分类建议

| 类型 | 示例 | 建议位置 |
| --- | --- | --- |
| 算法口径 | `calculate_dii`、售罄概率模型 | 代码中的 `MethodProvider` |
| 可配置阈值 | `shelf.short_life_days`、`grade.category.dii_p1` | 规则中心，未来可图谱化 |
| 客户标定参数 | `transfer.transport_cost_rate`、`benefit.*` | 规则中心，必须带 owner、版本和审批记录 |
| 覆盖关系 | 品类覆盖、SKU 覆盖、仓对路线覆盖 | 图谱关系或规则源适配器 |

## 未来演进

1. 扩展默认规则 JSON 的治理字段，例如 `unit`、`rule_type`、`business_owner`、`calibration_required`。
2. 继续完善 `GraphRuleSource` 的真实 NebulaGraph 部署验证。
3. 增加规则热刷新和版本审计能力。
4. 扩展诊断证据链中的 `RuleMatch` 引用范围，让 L4/L5 和 simulation 也输出规则命中证据。
