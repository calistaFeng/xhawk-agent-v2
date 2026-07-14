# xHawk 服务启动手册规范化设计

日期：2026-07-14

## 1. 背景与目标

`docs/service-startup-cheatsheet.md` 已包含本地依赖、PostgreSQL、Redis、NebulaGraph、FastAPI、Dify Smoke Test 和执行追踪命令，但内容按功能逐步追加，存在章节编号重复、相同投影流程分散、规则导入和 TAG/Edge 导入边界不清等问题。同时，文档没有说明开发人员如何在 VS Code 中连接 PostgreSQL，以及如何从 VS Code 终端进入 NebulaGraph。

本次只规范启动和运维手册，不修改应用、脚本、数据库 schema 或 Docker 配置。整理后的文档应让开发人员能够从空的本地运行环境开始，按确定顺序完成服务启动、数据初始化、图谱投影、规则导入、数据库连接和 API 验证。

## 2. 已确认决策

| 决策项 | 结论 |
| --- | --- |
| 目标文档 | 原位整理 `docs/service-startup-cheatsheet.md`。 |
| 整理方式 | 采用“完整启动主链路 + 分步骤详解”，不拆分成多份操作手册。 |
| 数据库连接范围 | 同时覆盖 PostgreSQL 和 NebulaGraph。 |
| PostgreSQL 连接方式 | 给出 VS Code PostgreSQL 扩展的连接字段和验证 SQL。 |
| NebulaGraph 连接方式 | 使用 VS Code 集成终端进入 `nebula-console`；图形操作继续使用 NebulaGraph Studio。 |
| 数据导入范围 | 分别说明 PostgreSQL seed、NebulaGraph DDL、TAG/Edge 投影和规则投影。 |
| 命令风格 | 使用可直接复制的 PowerShell 命令，并明确执行目录。 |
| 安全边界 | 日常启动流程不删除数据卷；重置数据只作为显式警告，不提供易误执行的一键删除命令。 |

## 3. 内容范围

### 3.1 本次包含

1. 增加运行架构、服务端口和默认本地连接参数总览。
2. 增加从依赖启动到 FastAPI 验证的最短完整流程。
3. 明确 PostgreSQL 初始化与 `seed_demo_ontology.py` 的职责。
4. 明确 `execute_nebula_ddl.py` 分别创建业务 TAG/Edge schema 和规则 schema，不负责写入业务数据。
5. 单列 `project_postgres_to_nebula.py` 的 TAG/Edge 导入流程，区分只生成 nGQL 与使用 `--execute` 写入。
6. 单列 `project_rules_to_nebula.py` 的规则导入流程，说明其生成 `RulePolicy`、`OntologyRule` 和规则覆盖关系。
7. 说明 `regress_nebula_projection.py` 的一键编排行为，以及 `--seed`、`--ddl` 的影响。
8. 增加 VS Code 连接 PostgreSQL 的逐步配置和只读验证 SQL。
9. 增加 VS Code 集成终端连接 NebulaGraph 的命令和验证 nGQL，并保留 Studio 图形入口。
10. 重新编号 FastAPI、Dify、测试、执行追踪和停止服务章节。
11. 增加常见问题和安全提示，解释首次初始化、schema 生效延迟、宿主机与容器地址差异。

### 3.2 本次不包含

- 不安装或修改 VS Code 扩展。
- 不创建 `.vscode/settings.json`，避免提交个人数据库连接和密码。
- 不把 NebulaGraph 描述成 PostgreSQL 兼容数据库，也不编造通用 SQL 客户端连接能力。
- 不修改 `app/rules/default_ontology_rules.json`、生成的 nGQL、DDL 或投影脚本。
- 不执行 seed、DDL、投影或数据卷重建，不改变用户当前 Docker 数据。
- 不改变 FastAPI、Dify OpenAPI 或现有接口返回结构。

## 4. 文档结构

整理后的启动手册按操作顺序组织：

1. 文档用途、适用范围和前置条件。
2. 服务与端口速查表。
3. 最短完整启动流程。
4. 安装 Python 依赖。
5. 启动 PostgreSQL、Redis 和 NebulaGraph。
6. 初始化并验证 PostgreSQL。
7. 创建 NebulaGraph 业务 DDL 和规则 DDL。
8. 导入 TAG/Edge 节点和关系。
9. 导入规则节点和覆盖关系。
10. 执行一键投影回归与结果检查。
11. 在 VS Code 中连接 PostgreSQL。
12. 在 VS Code 中连接和查询 NebulaGraph。
13. 启动并验证 FastAPI。
14. 配置 Dify 地址并执行 Smoke Test。
15. 运行测试与质量检查。
16. 常用接口验证。
17. 开发/测试执行追踪。
18. 停止服务、数据持久化和重置风险。

## 5. 数据导入顺序与边界

标准数据流固定为：

```text
PostgreSQL init SQL
  -> seed_demo_ontology.py 写入事实对象镜像
  -> execute_nebula_ddl.py 创建图空间、业务 TAG 和 Edge schema
  -> execute_nebula_ddl.py ontology/schema/ontology_rule_schema.ngql 创建规则 schema
  -> backfill_object_links.py 回填待投影的对象关系
  -> project_postgres_to_nebula.py --execute 写入业务 TAG/Edge
  -> project_rules_to_nebula.py --execute 写入 RulePolicy/OntologyRule
  -> smoke_nebula_projection.py + smoke_nebula_api.py 验证
```

文档必须同时给出两种执行方式：

- 分步方式：适合定位 DDL、事实投影或规则投影中的具体错误。
- 一键方式：使用 `regress_nebula_projection.py --seed --ddl` 完成完整刷新和回归检查。

所有命令以脚本当前参数为准。未带 `--execute` 的两个投影脚本只更新 `db/generated/*.ngql`，不会写入 NebulaGraph；文档必须显式标注这一区别。

## 6. VS Code 数据库连接设计

### 6.1 PostgreSQL

文档给出宿主机连接字段：

| 字段 | 本地值 |
| --- | --- |
| Host | `localhost` |
| Port | `5432` |
| Database | `xhwak_db` |
| User | `xhwak` |
| Password | `xhwak_secret` |
| SSL | 本地开发关闭或使用 Prefer |

连接后使用 `SELECT current_database(), current_user;` 和针对项目表的只读查询验证。文档提醒这些是本地 Docker 默认开发凭据，不得用于生产，也不得写入工作区级 VS Code 配置。

### 6.2 NebulaGraph

NebulaGraph 不使用 PostgreSQL 协议。VS Code 内的主流程是通过集成终端执行 `docker exec -it xhawk-nebula-console nebula-console ...`，然后运行：

```ngql
USE xhawk_ontology;
SHOW TAGS;
SHOW EDGES;
```

需要图形探索时，文档引导开发人员访问 `http://localhost:7001`，并使用 Docker 网络内地址 `nebula-graphd:9669` 登录 Studio。宿主机程序直连 graphd 时则使用 `localhost:9669`，避免混淆容器地址与宿主机地址。

## 7. 验证与验收

本次为文档修改，不启动或重置数据库。完成编辑后执行以下静态检查：

1. 核对所有命令引用的脚本、Compose 服务和文件实际存在。
2. 核对脚本参数与 `argparse` 定义一致。
3. 核对 PostgreSQL、Redis、NebulaGraph 和 FastAPI 端口与 Compose/config 一致。
4. 检查 Markdown 标题层级和编号连续，无重复章节。
5. 检查文档明确区分生成 nGQL 与真实执行写入。
6. 检查日常流程不包含删除数据卷等破坏性命令。
7. 检查 Git diff 只包含目标手册、设计说明和仓库要求的开发留痕，不覆盖用户其他未提交修改。

## 8. 开发留痕

完成启动手册编辑后，在 `Development traces/` 新增一份简短开发摘要，记录新增的规则导入、TAG/Edge 导入、VS Code 数据库连接流程以及静态验证结果。该摘要不复制整份启动手册，只记录本阶段完成内容和关键文件。
