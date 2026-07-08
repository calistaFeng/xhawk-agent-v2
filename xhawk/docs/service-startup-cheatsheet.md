# 服务启动命令速查

本文档只放可复制的本地启动和验证命令。默认从项目目录 `D:\documents\xhawk_agent\xhawk` 执行。

## 0. 进入项目目录

```powershell
cd D:\documents\xhawk_agent\xhawk
```

## 1. 安装依赖

```powershell
pip install -r requirements.txt
pip install -e .
```

## 2. 启动 PostgreSQL 和 Redis

当前默认运行路径使用 PostgreSQL 本体镜像作为本地 ODS/数据湖仓替身，Redis 宿主机端口是 `6380`，容器内仍是 `6379`。

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml up -d postgres redis
```

查看容器状态：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml ps
```

停止服务：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml down
```

> 注意：数据库 init SQL 只在数据卷首次创建时执行。修改 `db/init/001_create_tables.sql` 后，如需重放建表脚本，需要删除对应 PostgreSQL 数据卷后重建。

## 3. 初始化并验证数据库

先启动 PostgreSQL，再执行：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\verify_db.py
```

写入 realistic ontology mirror 数据到 PostgreSQL：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\seed_demo_ontology.py
```

该 seed 数据覆盖 ERP/WMS/POS/计划/财务的本体对象镜像，包括品类、仓库、SKU、库存、批次、采购订单、采购价、销售、预测、预算和资金占用。

## 4. 启动 xHawk FastAPI PostgreSQL-backed 服务

用于本地开发、pytest、Dify OpenAPI Tool 联调。

```powershell
cd D:\documents\xhawk_agent\xhawk

docker compose -f infrastructure/docker/docker-compose.yml up -d postgres redis

Xhwak 数据库验证 PostgreSQL：
python scripts\verify_db.py   
python scripts\seed_demo_ontology.py   #映射写入

$env:REPOSITORY_TYPE="postgres"
$env:DATABASE_URL="postgresql+asyncpg://xhwak:xhwak_secret@localhost:5432/xhwak_db"
$env:TENANT_ID="T001"
$env:DEFAULT_SNAPSHOT_ID="SNAP-20260702-POSTGRES-REALISTIC"

python -m uvicorn app.main:app --host 0.0.0.0 --port 8010 --reload
```

健康检查：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/health
```

期望返回：

```text
status=ok
repository_type=postgres
repository=PostgresGraphRepository
```

默认运行时事实数据源使用 PostgreSQL；如需验证 NebulaGraph 主读路径，可在已完成 DDL 和投影写入后设置：

```powershell
$env:REPOSITORY_TYPE="nebula"
```

此时 `/health` 应返回：

```text
repository_type=nebula
repository=NebulaGraphRepository
```

注意：当前 NebulaGraphRepository 已实现 P0 投影 Tag 的结构化读取，库存批次、成本财务等事实对象已纳入 NebulaGraph 主读路径。修改投影后建议运行 `python scripts\regress_nebula_projection.py`。

## 5. Dify 访问 FastAPI 的地址

Dify 在 Docker 中运行时，OpenAPI server URL 使用：

```text
http://host.docker.internal:8010
```

Dify 和 FastAPI 都在本机直接运行时，OpenAPI server URL 使用：

```text
http://127.0.0.1:8010
```

## 6. Dify 工具 Smoke Test

先启动 PostgreSQL-backed FastAPI 服务，再运行：

```powershell
cd D:\documents\xhawk_agent\xhawk
powershell -ExecutionPolicy Bypass -File scripts\smoke_dify_tools.ps1
```

指定 API 地址：

```powershell
cd D:\documents\xhawk_agent\xhawk
powershell -ExecutionPolicy Bypass -File scripts\smoke_dify_tools.ps1 -BaseUrl "http://127.0.0.1:8010"
```

## 7. 测试和质量检查

完整测试：

```powershell
cd D:\documents\xhawk_agent\xhawk
pytest
```

Dify-facing contract 测试：

```powershell
cd D:\documents\xhawk_agent\xhawk
pytest tests\test_dify_contract.py
```

代码检查：

```powershell
cd D:\documents\xhawk_agent\xhawk
ruff check .
mypy .
```

编译检查：

```powershell
cd D:\documents\xhawk_agent\xhawk
python -m compileall -q app
```

## 8. 常用接口手动验证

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

NebulaGraph 只读 adapter：品类到 SKU：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/api/v1/graph/nebula/category/CAT-FRUIT/skus
```

NebulaGraph 只读 adapter：SKU 供应链信号：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/api/v1/graph/nebula/sku/MAT-FR-005/signals
```

NebulaGraph 只读 adapter：风险到动作建议：

```powershell
Invoke-RestMethod -Method Get -Uri http://127.0.0.1:8010/api/v1/graph/nebula/risk/11111111-1111-4111-8111-111111111111/actions
```

## 9. NebulaGraph 服务

NebulaGraph 作为本体服务层，承载 Object/Property/Link/RiskEvent/Action/ReasonCard，用于知识图谱查询、风险传播分析和证据链追溯。

### 启动 NebulaGraph

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml up -d nebula-metad nebula-graphd nebula-storaged nebula-console nebula-studio
```

服务组件：

| 服务            | 端口                 | 说明                   |
| --------------- | -------------------- | ---------------------- |
| nebula-metad    | 9559 / 19559         | 元数据存储             |
| nebula-graphd   | 9669 / 19669         | 查询入口               |
| nebula-storaged | 9779 / 19779 / 19789 | 数据存储               |
| nebula-studio   | 7001                 | 可视化工具             |
| nebula-console  | -                    | 自动注册 storaged 主机 |

### 验证 NebulaGraph

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\verify_nebula.py
```

期望输出：

```text
==================================================
NebulaGraph 服务验证
==================================================
✓ NebulaGraph Metad: running
✓ NebulaGraph Graphd: running
✓ NebulaGraph Storaged: running
✓ NebulaGraph Studio: accessible
==================================================
✓ 所有 NebulaGraph 服务运行正常！

访问地址：
  - NebulaGraph Studio: http://localhost:7001
  - Graph Service: localhost:9669

连接信息：
  - 用户名: root
  - 密码: nebula
```

### 访问 NebulaGraph Studio

打开浏览器访问：

```text
http://localhost:7001
```

连接配置：

- 主机地址：`nebula-graphd`
- 端口：`9669`
- 用户名：`root`
- 密码：`nebula`

### 创建 DDL、投影数据并验证

先写入 PostgreSQL realistic ontology mirror，再刷新 NebulaGraph 投影 nGQL：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\seed_demo_ontology.py
python scripts\project_postgres_to_nebula.py
```

创建 NebulaGraph DDL：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\execute_nebula_ddl.py
```

DDL 创建后执行投影写入：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\project_postgres_to_nebula.py --execute
```

执行 Nebula 投影回归检查：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\regress_nebula_projection.py
```

当前回归检查会自动执行：

```text
python scripts\project_postgres_to_nebula.py --execute
python scripts\smoke_nebula_projection.py
python scripts\smoke_nebula_api.py
```

其中 `smoke_nebula_api.py` 会强制以 `repository_type=nebula` 构造 API 层，校验 FastAPI 主读路径能读到 `OnhandInventory`、`BatchLot`、`SKUCost`、`CostFinance`，并验证 L1/L5 诊断不只是依赖生成的 nGQL 文件。

当前投影 smoke test 会校验：

```text
SHOW TAGS -> 29
SHOW EDGES -> 59
ProductCategory -> SKU
RiskEvent -> ActionRecommendation
```

如需从空环境完整刷新 seed、DDL、投影和回归，可执行：

```powershell
cd D:\documents\xhawk_agent\xhawk
python scripts\regress_nebula_projection.py --seed --ddl
```

> 注意：如果重新执行了 DDL，建议等待十几秒后再执行 `python scripts\regress_nebula_projection.py`。否则 Studio 可能已经能看到 schema，但边查询暂时为空。

### Studio 中查看已投影数据

进入 Studio 的 Console / nGQL 查询页后，先选择图空间：

```ngql
USE xhawk_ontology;
SHOW TAGS;
SHOW EDGES;
```

查看水蜜桃 SKU 顶点：

```ngql
FETCH PROP ON SKU "T001:SKU:MAT-FR-005" YIELD properties(vertex);
```

查看水果品类下的 SKU：

```ngql
GO FROM "T001:ProductCategory:CAT-FRUIT" OVER CAT_HAS_SKU YIELD dst(edge);
```

查看风险事件到动作建议：

```ngql
GO FROM "T001:RiskEvent:11111111-1111-4111-8111-111111111111" OVER RISK_RECOMMENDS_ACTION YIELD dst(edge);
```

查看动作建议顶点：

```ngql
FETCH PROP ON ActionRecommendation "T001:ActionRecommendation:22222222-2222-4222-8222-222222222222" YIELD properties(vertex);
```

如果使用 Studio 的 Explore 可视化页面，输入完整 VID，而不是只输入业务 ID。例如：

```text
T001:ProductCategory:CAT-FRUIT
```

然后选择 1-hop 展开 `CAT_HAS_SKU`。

### 停止 NebulaGraph

```powershell
cd D:\documents\xhawk_agent\xhawk
docker compose -f infrastructure/docker/docker-compose.yml down nebula-metad nebula-graphd nebula-storaged nebula-console nebula-studio
```

> 注意：首次启动时，nebula-console 会自动执行 `ADD HOSTS` 命令注册 storaged 主机。如果需要重新初始化数据，需删除数据卷后重启。

### 演进定位

当前 MVP 先用 PostgreSQL 保存事实对象镜像；NebulaGraph 是下一阶段知识图谱/本体图谱层，用于承载对象关系、风险传播、供应链路径和 ReasonCard 链路。后续可从 `aquilair_object` / `object_link` 将对象和关系投影到 NebulaGraph。
