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
└── schema/
    └── tag_edge_endpoint_standard.md
```

## 设计原则

1. 湖仓或 PostgreSQL 镜像层保存事实数据，NebulaGraph 保存关系、拓扑和本体语义。
2. Agent 不直接拼 SQL 或 nGQL，而是通过本体服务、语义层和预定义工具获取数据。
3. NebulaGraph Tag/Edge 必须有稳定命名、明确端点和可追溯的物理表投影来源。
4. 物理表字段不直接等于图谱属性，必须经过投影规则筛选、聚合或标准化。
5. 先稳定设计表，再生成或修订可执行 DDL。

## 当前结论

现有 `db/init/nebula_ontology_schema.ngql` 可以作为历史初稿参考，但暂不视为最终本体 schema。后续应以 `projection/graph_projection_design.md` 和 `schema/tag_edge_endpoint_standard.md` 为准，重新生成 NebulaGraph DDL。
