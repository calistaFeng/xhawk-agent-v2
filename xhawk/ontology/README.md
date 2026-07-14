# xHawk Ontology 工作区

本目录用于集中管理供应链本体、图谱投影和 NebulaGraph schema 设计资产。

当前阶段的目标不是把所有数据库初始化文件迁走，而是先把“本体设计资产”和“运行初始化脚本”分开：

- `db/init/`：继续承载 PostgreSQL、Docker 启动所需的数据库初始化脚本。
- `ontology/`：承载本体对象、Tag/Edge 标准、物理表到图谱的投影规则，以及后续 NebulaGraph DDL。

## 目录结构

```text
ontology/
├── README.md
├── database/
│   └── postgres_object_model.md
├── projection/
│   └── graph_projection_design.md
├── query/
│   ├── audit.py
│   ├── builder.py
│   ├── models.py
│   └── reasoning.py
├── rules/
│   ├── center.py
│   ├── models.py
│   ├── sources.py
│   └── README.md
├── schema/
│   ├── ontology_rule_schema.ngql
│   └── tag_edge_endpoint_standard.md
├── semantic/
│   ├── business_terms.json
│   ├── models.py
│   └── service.py
└── services/
    └── data_service.py
```

## 当前主链路

```text
NL
→ ontology.semantic 白名单语义计划
→ ontology.query 模板化 nGQL
→ NqlAuditGuard 只读审计
→ NebulaGraphQueryRepository.execute_audited()
→ GraphReasoningService 结构化关系路径
→ semantic_query_service 汇总事实与上下文
```

## 设计原则

1. 湖仓或 PostgreSQL 镜像层保存事实数据，NebulaGraph 保存关系、拓扑和本体语义。
2. Agent 不直接拼 SQL 或 nGQL，而是通过本体服务、语义层和预定义工具获取数据。
3. NebulaGraph Tag/Edge 必须有稳定命名、明确端点和可追溯的物理表投影来源。
4. 物理表字段不直接等于图谱属性，必须经过投影规则筛选、聚合或标准化。
5. 先稳定设计表，再生成或修订可执行 DDL。
6. 规则中心代码集中在 `ontology/rules/`，默认仍可读取 JSON 规则；图谱化规则通过 `GraphRuleSource` 接入。
7. 自然语言查询必须先经过 `ontology/semantic/` 收敛为白名单语义计划，再由 `ontology/query/` 模板化生成并审计 nGQL。

## 企业级 NL 到图谱推理链路

当前语义查询链路按三层拆分：

1. `ontology/semantic/`：维护 `business_terms.json` 业务术语词典，把自然语言同义词映射为本体实体、指标和意图。
2. `ontology/query/GraphQueryBuilder`：只消费 `SemanticQueryPlan`，按白名单 Tag/Edge 模板生成 nGQL。
3. `ontology/query/NqlAuditGuard` 和 `GraphReasoningService`：审计只读 nGQL，并把执行结果组装为结构化关系路径。

安全边界：

- Agent 不传入 SQL/nGQL。
- LLM 可以辅助模糊匹配，但最终输出必须落入术语词典和语义计划白名单。
- `NebulaGraphQueryRepository.execute_audited()` 是动态图查询唯一执行入口。
- 图谱负责关系遍历和推理上下文，库存金额、DII、超储率等计算仍在 Python 服务层完成。

## 当前结论

现有 `db/init/nebula_ontology_schema.ngql` 可以作为历史初稿参考，但暂不视为最终本体 schema。后续应以 `projection/graph_projection_design.md` 和 `schema/tag_edge_endpoint_standard.md` 为准，重新生成 NebulaGraph DDL。
