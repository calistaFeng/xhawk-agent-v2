# xHawk 本地服务启动与数据库操作手册

本文档提供 xHawk 本地开发环境的启动、数据初始化、NebulaGraph 投影、数据库连接和验证命令。除非特别说明，所有 PowerShell 命令均从项目目录 `D:\documents\xhawk_agent\xhawk` 执行。

当前运行边界：

- PostgreSQL 保存 staging 事实对象镜像，作为 seed 和 NebulaGraph 投影的数据源。
- NebulaGraph 保存在线诊断使用的业务图谱和规则图谱。
- FastAPI 在线查询使用 `REPOSITORY_TYPE=nebula` 和 `RULE_SOURCE=nebula`。
- Redis 宿主机端口是 `6380`，容器内端口仍是 `6379`。

## 1. 前置条件

本地需要安装：

- Python 3.11；
- Docker Desktop，并使用 Linux containers；
- VS Code；
- PowerShell。

进入项目目录：

```powershell
cd D:\documents\xhawk_agent\xhawk
```

## 2. 服务与端口速查

| 服务                 | Compose 服务名      | 容器名                    | 宿主机地址                | 用途                       |
| -------------------- | ------------------- | ------------------------- | ------------------------- | -------------------------- |
| PostgreSQL           | `postgres`        | `xhwak-postgres`        | `localhost:5432`        | staging 数据与执行追踪存储 |
| Redis                | `redis`           | `xhwak-redis`           | `localhost:6380`        | 本地缓存                   |
| NebulaGraph Metad    | `nebula-metad`    | `xhawk-nebula-metad`    | `localhost:9559`        | 图谱元数据                 |
| NebulaGraph Graphd   | `nebula-graphd`   | `xhawk-nebula-graphd`   | `localhost:9669`        | nGQL 查询入口              |
| NebulaGraph Storaged | `nebula-storaged` | `xhawk-nebula-storaged` | `localhost:9779`        | 图数据存储                 |
| NebulaGraph Console  | `nebula-console`  | `xhawk-nebula-console`  | 无宿主机端口              | 注册 storaged、执行 nGQL   |
| NebulaGraph Studio   | `nebula-studio`   | `xhawk-nebula-studio`   | `http://localhost:7001` | 图谱可视化查询             |
| FastAPI              | 本地进程            | 无                        | `http://127.0.0.1:8010` | xHawk API 与 Dify Tool     |

> `xhwak` 与 `xhawk` 是仓库中的既有命名。数据库和部分容器使用 `xhwak`，Python 包和 NebulaGraph 容器使用 `xhawk`，请按表格中的实际名称操作。

## 3. 最短完整启动流程

首次搭建或需要完整刷新本地演示数据时，按以下顺序执行。

### 3.1 安装依赖

```powershell
cd D:\documents\xhawk_agent\xhawk
pip install -r requirements.txt
pip install -e .
```

### 3.2 启动基础设施

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml up -d postgres redis nebula-metad nebula-graphd nebula-storaged nebula-console nebula-studio
docker compose -f infrastructure/docker/docker-compose.yml ps
```

等待 PostgreSQL、NebulaGraph Metad、Graphd、Storaged 和 Studio 显示为 `healthy` 后继续。

### 3.3 验证数据库服务

```powershell
python scripts\verify_db.py
python scripts\verify_nebula.py
```

### 3.4 完整初始化并回归

```powershell
python scripts\regress_nebula_projection.py --seed --ddl
```

该命令依次完成：PostgreSQL seed、业务 DDL、规则 DDL、`object_link` 回填、业务 TAG/Edge 投影、规则投影和 NebulaGraph/API Smoke Test。

### 3.5 启动 FastAPI

```powershell
$env:REPOSITORY_TYPE="nebula"
$env:RULE_SOURCE="nebula"
$env:TENANT_ID="T001"
$env:DEFAULT_SNAPSHOT_ID="SNAP-20260702-POSTGRES-REALISTIC"
$env:DATABASE_URL="postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
$env:REDIS_URL="redis://localhost:6380/0"
$env:NEBULA_GRAPH_SPACE="xhawk_ontology"
$env:NEBULA_CONSOLE_CONTAINER="xhawk-nebula-console"
$env:NEBULA_GRAPH_ADDR="nebula-graphd"
$env:NEBULA_GRAPH_PORT="9669"
$env:NEBULA_USER="root"
$env:NEBULA_PASSWORD="nebula"

python -m uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

环境变量必须在启动 FastAPI 的同一个 PowerShell 终端中设置。已经运行的进程不会自动读取后来设置的变量；若 `/openapi.json` 中没有 `/api/v1/traces` 路径，请停止该 FastAPI 进程后按上述命令重新启动。

另开一个 PowerShell 终端验证：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/health
```

## 4. PostgreSQL 初始化与数据写入

### 4.1 启动并验证 PostgreSQL

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml up -d postgres
python scripts\verify_db.py
```

`db/init/001_create_tables.sql` 和 `db/init/002_create_trace_tables.sql` 由 PostgreSQL 容器在数据卷首次创建时执行。修改初始化 SQL 后，仅重启容器不会自动重放脚本。

### 4.2 写入本地演示数据

```powershell
python scripts\seed_demo_ontology.py
```

该脚本向 PostgreSQL 写入 ERP、WMS、POS、计划和财务相关的事实对象镜像，包括品类、仓库、SKU、库存、批次、采购单、成本、销售、预测、预算和资金占用等数据。

如果随后单独执行图谱投影，应先回填对象关系：

```powershell
python scripts\backfill_object_links.py
```

### 4.3 通过容器终端检查 PostgreSQL

```powershell
docker exec -it xhwak-postgres psql -U xhwak -d xhwak_db
```

进入 `psql` 后可执行：

```sql
SELECT current_database(), current_user;
SELECT object_type, COUNT(*)
FROM aquilair_object
WHERE tenant_id = 'T001'
GROUP BY object_type
ORDER BY object_type;
SELECT COUNT(*) AS object_link_count FROM object_link WHERE tenant_id = 'T001';
```

## 5. NebulaGraph Schema 创建流程

NebulaGraph 中需要区分两类操作：

- DDL 创建 TAG、Edge 和索引等 schema，不写入业务顶点数据。
- 投影脚本使用 `INSERT VERTEX` 和 `INSERT EDGE` 写入实际业务数据和规则数据。

### 5.1 启动 NebulaGraph

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml up -d nebula-metad nebula-graphd nebula-storaged nebula-console nebula-studio
docker compose -f infrastructure/docker/docker-compose.yml ps
python scripts\verify_nebula.py
```

### 5.2 创建业务 TAG/Edge Schema

```powershell
python scripts\execute_nebula_ddl.py
```

默认读取 `db/init/nebula_ontology_schema.ngql`，创建图空间 `xhawk_ontology`、业务 TAG、业务 Edge 和相关索引。

### 5.3 创建规则 Schema

```powershell
python scripts\execute_nebula_ddl.py ontology\schema\ontology_rule_schema.ngql
```

该 DDL 创建 `RulePolicy`、`OntologyRule`、`OVERRIDES_RULE` 及相关索引。未执行规则 DDL 时，规则投影会因 TAG 或 Edge 不存在而失败。

> NebulaGraph schema 变更可能需要短暂传播时间。如果 DDL 刚执行成功但投影提示 TAG/Edge 不存在，请等待约 10 至 15 秒后重试投影，不需要删除数据卷。

## 6. TAG/Edge 顶点与关系导入流程

这里的“TAG 节点导入”分为两步：先用 DDL 创建 TAG 类型，再把 PostgreSQL 对象投影成带有对应 TAG 的 Vertex，并写入 Edge 关系。

### 6.1 前置条件

执行前确认：

1. PostgreSQL 已完成 seed；
2. `backfill_object_links.py` 已执行；
3. NebulaGraph 业务 DDL 已创建；
4. PostgreSQL 与 NebulaGraph 容器均正常运行。

### 6.2 只生成 nGQL 文件

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\backfill_object_links.py
python scripts\project_postgres_to_nebula.py
```

默认生成：

```text
db/generated/nebula_p0_projection.ngql
```

此模式只生成和覆盖本地 nGQL 文件，不会写入 NebulaGraph。可先检查文件：

```powershell
Get-Content -Encoding UTF8 db\generated\nebula_p0_projection.ngql -TotalCount 30
```

### 6.3 真实写入 NebulaGraph

```powershell
python scripts\project_postgres_to_nebula.py --execute
```

`--execute` 会在生成 nGQL 后，通过 `xhawk-nebula-console` 将 Vertex 和 Edge 写入 `xhawk_ontology`。

### 6.4 导入后验证

```powershell
python scripts\smoke_nebula_projection.py
python scripts\smoke_nebula_api.py
```

Smoke Test 会验证关键 TAG/Edge 命名、品类到 SKU、库存到 SKU/仓库/批次、风险到动作建议、规则读取以及 FastAPI NebulaGraph 主读路径。

## 7. 规则导入流程

规则离线源文件是：

```text
app/rules/default_ontology_rules.json
```

在线运行时，FastAPI 通过 `RULE_SOURCE=nebula` 从 `OntologyRule` TAG 读取规则。修改 JSON 后必须重新执行规则投影，NebulaGraph 中的在线规则才会更新。

### 7.1 确认规则 Schema 已创建

```powershell
python scripts\execute_nebula_ddl.py ontology\schema\ontology_rule_schema.ngql
```

### 7.2 只生成规则 nGQL

```powershell
python scripts\project_rules_to_nebula.py
```

默认生成：

```text
db/generated/nebula_rule_projection.ngql
```

此模式不会写入 NebulaGraph。可先检查生成内容：

```powershell
Get-Content -Encoding UTF8 db\generated\nebula_rule_projection.ngql -TotalCount 30
```

### 7.3 真实写入规则节点和覆盖关系

```powershell
python scripts\project_rules_to_nebula.py --execute
```

该命令写入：

- 一个默认 `RulePolicy` 顶点；
- `OntologyRule` 规则顶点；
- `OVERRIDES_RULE` 覆盖关系。

规则覆盖优先级保持为 `SKU > CATEGORY > GLOBAL > default`。GLOBAL 规则从默认 `RulePolicy` 指向规则；CATEGORY 和 SKU 规则分别从对应业务顶点指向规则。

### 7.4 验证规则读取

```powershell
python scripts\smoke_nebula_projection.py
```

也可以在 NebulaGraph Console 或 Studio 中执行：

```ngql
USE xhawk_ontology;
FETCH PROP ON OntologyRule "T001:OntologyRule:GLOBAL:GLOBAL:grade.category.dii_p0"
YIELD properties(vertex);
```

## 8. 一键投影和回归流程

推荐使用 `regress_nebula_projection.py` 保证执行顺序一致。

### 8.1 首次完整初始化

```powershell
python scripts\regress_nebula_projection.py --seed --ddl
```

### 8.2 已有 Schema，仅刷新数据和规则

```powershell
python scripts\regress_nebula_projection.py
```

### 8.3 参数说明

| 参数             | 行为                                                |
| ---------------- | --------------------------------------------------- |
| 无参数           | 回填关系、写入业务图、写入规则并执行两个 Smoke Test |
| `--seed`       | 在上述流程前重新写入 PostgreSQL 演示事实数据        |
| `--ddl`        | 在上述流程前执行业务 DDL 和规则 DDL                 |
| `--seed --ddl` | 从 PostgreSQL seed 到图谱/API 验证的完整本地刷新    |

脚本内部顺序如下：

```text
seed（可选）
  -> 业务 DDL 和规则 DDL（可选）
  -> object_link 回填
  -> PostgreSQL 业务对象投影
  -> JSON 规则投影
  -> 图结构与关键路径 Smoke Test
  -> FastAPI NebulaGraph 主读路径 Smoke Test
```

## 9. 在 VS Code 中连接 PostgreSQL

### 9.1 安装数据库扩展

1. 在 VS Code 中按 `Ctrl+Shift+X` 打开 Extensions。
2. 搜索并安装可信的 PostgreSQL 客户端扩展，例如 Microsoft 发布的 `PostgreSQL` 扩展。
3. 按 `Ctrl+Shift+P` 打开命令面板，选择扩展提供的“新建 PostgreSQL 连接”命令。

不同扩展的菜单名称可能略有差异，但连接字段一致。

### 9.2 本地连接参数

| 字段         | 值                             |
| ------------ | ------------------------------ |
| Profile/Name | `xhawk-local-postgres`       |
| Host/Server  | `localhost`                  |
| Port         | `5432`                       |
| Database     | `xhwak_db`                   |
| User         | `xhwak`                      |
| Password     | `xhwak_secret`               |
| SSL          | 本地开发关闭，或选择`Prefer` |

连接字符串等价于：

```text
postgresql://xhwak:xhwak_secret@localhost:5432/xhwak_db
```

> 以上是仓库 Docker Compose 的本地开发默认凭据，不能用于生产环境。建议让扩展保存在用户级安全存储中，不要把密码写入 `.vscode/settings.json` 或提交到 Git。

### 9.3 在 VS Code 查询窗口验证

```sql
SELECT current_database(), current_user, version();

SELECT object_type, COUNT(*)
FROM aquilair_object
WHERE tenant_id = 'T001'
GROUP BY object_type
ORDER BY object_type;

SELECT COUNT(*) AS object_link_count
FROM object_link
WHERE tenant_id = 'T001';
```

### 9.4 宿主机与容器地址区别

| 调用位置                         | PostgreSQL Host | PostgreSQL Port |
| -------------------------------- | --------------- | --------------- |
| VS Code、PowerShell、本地 Python | `localhost`   | `5432`        |
| 同一 Compose 网络中的容器        | `postgres`    | `5432`        |

## 10. 在 VS Code 中连接 NebulaGraph

NebulaGraph 不使用 PostgreSQL 协议，不能套用 PostgreSQL 连接配置。仓库当前的标准方式是在 VS Code 集成终端中进入 `nebula-console`；需要图形浏览时使用 NebulaGraph Studio。

### 10.1 使用 VS Code 集成终端

在 VS Code 中按 ``Ctrl+` `` 打开终端，然后执行：

```powershell
docker exec -it xhawk-nebula-console nebula-console -addr nebula-graphd -port 9669 -u root -p nebula
```

连接后执行：

```ngql
USE xhawk_ontology;
SHOW TAGS;
SHOW EDGES;
SHOW TAG INDEXES;
SHOW EDGE INDEXES;
```

检查水蜜桃 SKU 和规则节点：

```ngql
FETCH PROP ON SKU "T001:SKU:MAT-FR-005" YIELD properties(vertex);
FETCH PROP ON OntologyRule "T001:OntologyRule:GLOBAL:GLOBAL:grade.category.dii_p0"
YIELD properties(vertex);
```

检查水果品类到 SKU 的关系：

```ngql
GO FROM "T001:ProductCategory:CAT-FRUIT"
OVER CAT_HAS_SKU
YIELD dst(edge);
```

### 10.2 使用 NebulaGraph Studio

浏览器访问：

```text
http://localhost:7001
```

Studio 连接参数：

| 字段     | 值                |
| -------- | ----------------- |
| Host     | `nebula-graphd` |
| Port     | `9669`          |
| User     | `root`          |
| Password | `nebula`        |

Studio 本身运行在 Docker 网络中，因此使用 `nebula-graphd`。宿主机上的原生 NebulaGraph 客户端直连时才使用 `localhost:9669`。

在 Studio 的 Console 中先执行 `USE xhawk_ontology;`。使用 Explore 页面时输入完整 VID，例如：

```text
T001:ProductCategory:CAT-FRUIT
```

然后选择 1-hop 展开 `CAT_HAS_SKU`。

## 11. 启动和验证 FastAPI

### 11.1 设置本地环境变量

```powershell
cd D:\documents\xhawk_agent\xhawk

$env:REPOSITORY_TYPE="nebula"
$env:RULE_SOURCE="nebula"
$env:TENANT_ID="T001"
$env:DEFAULT_SNAPSHOT_ID="SNAP-20260702-POSTGRES-REALISTIC"
$env:DATABASE_URL="postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
$env:REDIS_URL="redis://localhost:6380/0"
$env:NEBULA_GRAPH_SPACE="xhawk_ontology"
$env:NEBULA_CONSOLE_CONTAINER="xhawk-nebula-console"
$env:NEBULA_GRAPH_ADDR="nebula-graphd"
$env:NEBULA_GRAPH_PORT="9669"
$env:NEBULA_USER="root"
$env:NEBULA_PASSWORD="nebula"
```

### 11.2 启动服务

```powershell
python -m uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

### 11.3 健康检查

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/health
```

关键返回值应为：

```text
status=ok
repository_type=nebula
repository=NebulaGraphRepository
rule_source=nebula
```

## 12. Dify 连接与 Smoke Test

Dify 在 Docker 中运行时，OpenAPI server URL 使用：

```text
http://host.docker.internal:8010
```

Dify 和 FastAPI 都在宿主机直接运行时使用：

```text
http://127.0.0.1:8010
```

启动 FastAPI 后执行 Dify Tool Smoke Test：

```powershell
cd D:\documents\xhawk_agent\xhawk
powershell -ExecutionPolicy Bypass -File scripts\smoke_dify_tools.ps1 -BaseUrl "http://127.0.0.1:8010"
```

## 13. 测试与代码质量检查

完整测试：

```powershell
pytest
```

Dify-facing contract 测试：

```powershell
pytest tests\test_dify_contract.py
```

代码质量检查：

```powershell
ruff check .
mypy .
```

编译检查：

```powershell
python -m compileall -q app
```

## 14. 常用接口手动验证

L1 全局诊断：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/diagnosis/l1 -ContentType "application/json" -Body '{"warehouse_scope":[]}'
```

水蜜桃 L5 批次诊断：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/diagnosis/l5 -ContentType "application/json" -Body '{"sku_ids":["MAT-FR-005"],"warehouse_ids":[]}'
```

水蜜桃 7 天 7 折仿真：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/simulation/run -ContentType "application/json" -Body '{"scenario_type":"combined","sku_ids":["MAT-FR-005"],"assumptions":{"horizon_days":7,"discount":0.7}}'
```

提交动作回执：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/actions/submit -ContentType "application/json" -Body '{"action_ids":["ACT-001","ACT-002"],"actions":[],"approver":"demo-user","note":"MVP smoke test"}'
```

本体语义到图谱推理链路：

```powershell
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:8010/api/v1/graph/semantic/query -ContentType "application/json" -Body '{"user_query":"水果品类库存有点高，帮我看结构性失衡","category_id":"CAT-FRUIT"}'
```

## 15. 开发与测试执行追踪

执行追踪用于在一次运行结束后回放 Dify、Agent、工具、语义计划和审计 nGQL。完整说明见 `docs/execution-tracing.md`。

已有 PostgreSQL 数据卷需要补建追踪表时执行：

```powershell
Get-Content -Raw -Encoding UTF8 db/init/002_create_trace_tables.sql |
  docker exec -i xhwak-postgres psql -U xhwak -d xhwak_db
```

启用并启动追踪：

```powershell
$env:TRACE_ENABLED="true"
$env:TRACE_UI_ENABLED="true"
$env:TRACE_UI_BASE_URL="http://127.0.0.1:8010/internal/traces"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

追踪台地址：

```text
http://127.0.0.1:8010/internal/traces
```

## 16. 常见问题

### 16.1 投影脚本执行成功，但 Studio 中没有数据

先确认命令是否带有 `--execute`：

```powershell
python scripts\project_postgres_to_nebula.py --execute
python scripts\project_rules_to_nebula.py --execute
```

不带 `--execute` 时只会生成 `db/generated/*.ngql` 文件。

### 16.2 `SHOW TAGS` 有结果，但查询不到 Vertex

DDL 只创建 schema，不写入数据。执行：

```powershell
python scripts\backfill_object_links.py
python scripts\project_postgres_to_nebula.py --execute
```

### 16.3 FastAPI 启动时读取不到规则

按顺序执行：

```powershell
python scripts\execute_nebula_ddl.py ontology\schema\ontology_rule_schema.ngql
python scripts\project_rules_to_nebula.py --execute
python scripts\smoke_nebula_projection.py
```

并确认启动终端中设置了：

```powershell
$env:RULE_SOURCE="nebula"
```

### 16.4 VS Code 能连接 PostgreSQL，但容器应用连接失败

宿主机工具使用 `localhost:5432`，Compose 容器使用 `postgres:5432`。容器内不能用 `localhost` 指代 PostgreSQL 容器。

### 16.5 NebulaGraph DDL 刚成功，投影仍提示 schema 不存在

等待约 10 至 15 秒，然后执行：

```powershell
python scripts\regress_nebula_projection.py
```

### 16.6 数据库初始化 SQL 没有自动更新

PostgreSQL init SQL 只在数据卷首次创建时执行。日常开发不要为了重放 SQL 直接删除数据卷；如确需完整重建，应先确认备份、目标 Compose 项目和受影响的数据卷，再单独执行受控重建。

## 17. 停止服务与数据持久化

先在 FastAPI 终端按 `Ctrl+C` 停止本地 API。然后只停止本手册启动的 PostgreSQL、Redis 和 NebulaGraph 服务：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml stop postgres redis nebula-studio nebula-console nebula-graphd nebula-storaged nebula-metad
```

PostgreSQL、Redis 和 NebulaGraph 数据保存在命名卷中。无参数的 `docker compose stop` 或 `docker compose down` 会作用于同一 Compose 项目中的其他服务，包括可能正在使用的 TEI 模型容器，因此不作为日常停止命令。不要使用带数据卷删除选项的命令，也不要删除不属于 xHawk Compose 项目的容器或数据卷。
