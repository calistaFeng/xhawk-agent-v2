# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 项目总概览：

设计方案：[D:\documents\xhawk_agent\xhawk\Guidance Document\Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md](D:\documents\xhawk_agent\xhawk\Guidance Document\Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md)

### 架构总览

系统采用十层架构设计，自上而下分别为：

1. **接入层**：Web / API / 飞书机器人 / 移动端。
2. **对话编排层**：Dify Chatflow（多智能体协同对话入口）。
3. **智能体层**：6 个核心 Agent（星航者\(总调度react\+反思\)、库存通（L1\-L3库存诊断\+分析）、远见者（预测）、采购通（方案生成）、补给通（测试验证对比方案）、知行者（人工审核\+回写））。
4. **工作流层**：Dify Workflow（事件→诊断→方案→审批→回写端到端 DAG）。
5. **Skills 层**：30 个核心 Skill（按 10 大类编排的 Dify Workflow 或 Prompt 模板）。
6. **工具/方法层**：Method Provider（确定性计算微服务）\+ 外部 API 工具。
7. **知识层**：Dify Knowledge Pipeline（本体/规则/历史/SOP 知识化）。
8. **本体服务层**：NebulaGraph（承载 Object/Property/Link/RiskEvent/Action/ReasonCard）。
9. **数据源适配层**：ERP/WMS/计划/POS/财务只读 API/CDC。
10. **基础设施层**：K8s \+ Helm \+ PostgreSQL HA \+ Redis \+ Qdrant \+ Sandbox。

### 核心组件清单

| 组件                                             | 职责                                                  | Dify 形态                        | 部署方式            |
| ------------------------------------------------ | ----------------------------------------------------- | -------------------------------- | ------------------- |
| Aquilair Chatflow                                | 对话入口，经营会现场多轮追问                          | Dify Chatflow                    | Dify Web/API        |
| 星航者 Agent                                     | 统筹调度，收敛其他Agent结论                           | Dify Agent 节点                  | Dify API            |
| 库存通 / 远见者 / 采购通 / 补给通 / 知行者 Agent | 5个专业领域智能体                                     | Dify Agent 节点                  | Dify API            |
| 事件巡检 Workflow                                | 定时扫描 CapitalOverrunEvent                          | Dify Workflow\+ Trigger          | Dify Worker         |
| 诊断 Workflow\(L1\-L5\)                          | 五级分辨率诊断                                        | Dify Workflow（含并行分支）      | Dify Worker`<br>` |
| 方案沙箱 Workflow                                | 调拨/减采/促销/参数多方案对比                         | Dify Workflow（带 Sandbox 节点） | Dify Worker`<br>` |
| 审批 Workflow                                    | RiskEvent→ActionRec→审批→执行                      | Dify Workflow\+ Human Input      | Dify Worker         |
| 回写 Workflow                                    | 收益兑现 → 预算/资金口径                             | Dify Workflow\+ HTTP             | Dify Worker         |
| Knowledge Pipeline                               | 本体/规则/SOP 知识化                                  | Dify Knowledge Pipeline          | Dify Worker         |
| Method Provider                                  | 库存金额/周转/FEFO/净收益等确定性计算                 | 独立 Python 微服务               | K8s Deployment      |
| 本体服务                                         | Object/Property/Link/RiskEvent/Action/ReasonCard 存储 | NebulaGraph`<br>`              | StatefulSet         |
| Qdrant                                           | 向量检索（ReasonCard 历史/规则）                      | 独立集群                         | StatefulSet         |
| Redis                                            | 会话/上下文/消息（Redis Streams）                     | 独立集群                         | StatefulSet         |

## 当前项目进度概览：MVP阶段

xHawk 是一个面向 Dify 的供应链库存诊断 FastAPI 服务。当前 MVP 默认使用 PostgreSQL 本体镜像（realistic ontology mirror）读取更接近真实业务的供应链事实数据；PostgreSQL 在本地演示中作为 ODS/数据湖仓替身，NebulaGraph 作为后续知识图谱/关系图谱层预留。服务提供 L1-L5 多级诊断、what-if 仿真和动作提交回执接口。主要代码位于 [xhawk/](xhawk/)，仓库根目录本身只放项目级配置。

## 常用命令

以下命令默认从仓库根目录运行。

### 安装依赖

```bash
python -m pip install -r xhawk/requirements.txt
python -m pip install -e xhawk
```

### 启动 FastAPI 服务

```bash
uvicorn xhawk.app.main:app --host 0.0.0.0 --port 8010 --reload
```

健康检查：

```bash
curl http://127.0.0.1:8010/health
```

Dify Docker 访问本机服务时，OpenAPI server 使用 `http://host.docker.internal:8010`，对应配置文件是 [xhawk/openapi-tools.yaml](xhawk/openapi-tools.yaml)。

### 测试

```bash
python -m pytest xhawk/tests -v
```

运行单个测试文件：

```bash
python -m pytest xhawk/tests/test_diagnostics.py -v
```

运行单个测试函数：

```bash
python -m pytest xhawk/tests/test_diagnostics.py::test_l1_returns_structural_diagnosis -v
```

Dify 工具 smoke test 需要先启动 FastAPI：

```powershell
powershell -ExecutionPolicy Bypass -File xhawk\scripts\smoke_dify_tools.ps1
```

### 静态检查 / 编译检查

```bash
python -m ruff check xhawk/app xhawk/tests
python -m mypy xhawk/app
python -m compileall -q xhawk/app
```

Ruff 和 mypy 配置在 [xhawk/pyproject.toml](xhawk/pyproject.toml)。Python 目标版本是 3.11，ruff line length 是 120，mypy 开启 `disallow_untyped_defs = true`。

### 本地基础设施

启动 PostgreSQL 和 Redis：

```bash
docker compose -f xhawk/infrastructure/docker/docker-compose.yml up -d postgres redis
```

验证数据库表和示例数据：

```bash
python xhawk/scripts/verify_db.py
```

停止基础设施：

```bash
docker compose -f xhawk/infrastructure/docker/docker-compose.yml down
```

注意：Redis 映射到宿主机 `6380`，PostgreSQL 使用 `localhost:5432`，数据库名/用户/密码见 [xhawk/.env.example](xhawk/.env.example)。数据库 init SQL 只在数据卷首次创建时执行，修改 [xhawk/db/init/001_create_tables.sql](xhawk/db/init/001_create_tables.sql) 后需要删卷重建。

## 代码架构

### FastAPI 入口和接口契约

- [xhawk/app/main.py](xhawk/app/main.py) 创建 FastAPI app，并直接注册当前 MVP 的所有路由：`/health`、`/api/v1/snapshot/latest`、`/api/v1/diagnosis/l1` 到 `/l5`、`/api/v1/simulation/run`、`/api/v1/actions/submit`。
- [xhawk/app/models.py](xhawk/app/models.py) 是 API 层 Pydantic 请求/响应模型的权威位置。修改接口字段时，需要同步检查测试、[xhawk/openapi-tools.yaml](xhawk/openapi-tools.yaml) 和 Dify 相关文档。
- [xhawk/openapi-tools.yaml](xhawk/openapi-tools.yaml) 是 Dify Custom Tools 导入用 OpenAPI 文件；它不是自动生成的，接口契约变化时要手动维护。

### 诊断业务逻辑

- [xhawk/app/diagnostics.py](xhawk/app/diagnostics.py) 包含核心 `DiagnosisService`，实现 L1-L5 诊断和仿真：
  - L1：全局库存状态、TOP 异常品类、全局风险事件。
  - L2：单品类结构诊断、DII、超储金额、风险 SKU。
  - L3：SKU 级超储/短缺风险、动作建议、在途 PO 检查。
  - L4：仓间调拨计划、净收益检查、是否需要 L5 批次校验。
  - L5：批次效期/FEFO 风险、促销/清仓/调拨白名单建议。
  - Simulation：基于 L3/L4 输出做 MVP what-if 对比表。
- 诊断逻辑应通过 `GraphRepository` 读取数据，不应直接依赖具体数据源实现。

### 数据访问边界

- [xhawk/app/repository/__init__.py](xhawk/app/repository/__init__.py) 定义本体数据 dataclass、`GraphRepository` 抽象接口、`MockGraphRepository` 和 `PostgresGraphRepository`。
- [xhawk/app/repository/postgres.py](xhawk/app/repository/postgres.py) 是当前默认数据源，从 PostgreSQL `aquilair_object.payload` 读取本体化对象并映射为 repository dataclass；PostgreSQL 在 MVP 中作为本地 ODS/数据湖仓替身。
- [xhawk/app/repository/mock.py](xhawk/app/repository/mock.py) 保留为离线测试/回归数据源，包含演示用固定快照、品类、仓库、SKU、库存位置和批次数据。
- `MVP_ONTOLOGY_MAPPING` 明确了 Repository 对象到 SCM 本体对象的映射：Category→ProductCategory、Warehouse→OrgWarehouse、Sku→SKU、InventoryPosition→OnhandInventory、BatchLot→Lot。
- `repository_type` 默认是 `postgres`，可显式设置为 `mock` 用于离线测试；NebulaGraph 是后续知识图谱/关系图谱层预留，本次不作为运行依赖。

### 配置和数据库

- [xhawk/app/core/config.py](xhawk/app/core/config.py) 使用 `pydantic-settings` 从环境变量和 `.env` 加载配置。重要字段包括 `REPOSITORY_TYPE`、`TENANT_ID`、`DEFAULT_SNAPSHOT_ID`、`DATA_PLATFORM_API_URL`、`REMOTE_REPOSITORY_HTTP_ENABLED`。
- [xhawk/app/core/database.py](xhawk/app/core/database.py) 提供 SQLAlchemy async engine 和 session helpers，用于 PostgreSQL 集成验证和未来本地数据实现。
- [xhawk/app/orm/ontology.py](xhawk/app/orm/ontology.py) 是 PostgreSQL ORM 模型，覆盖通用对象、风险事件、动作推荐和沙箱分支。
- [xhawk/db/init/001_create_tables.sql](xhawk/db/init/001_create_tables.sql) 是本地 Postgres schema 和示例数据来源，包含 `aquilair_object`、`object_link`、`risk_event`、`action_recommendation`、`action_execution_log`、`sandbox_branch`、`audit_log`。

### Dify 集成资料

- [xhawk/docs/dify-smoke-test.md](xhawk/docs/dify-smoke-test.md) 记录本地工具 smoke test 和 Dify 导入后的检查点。
- [xhawk/docs/dify-canvas-node-spec.md](xhawk/docs/dify-canvas-node-spec.md) 描述 Dify Chatflow 画布、参数抽取、路由和会话变量。
- [xhawk/docs/dify-knowledge-retrieval-rules.md](xhawk/docs/dify-knowledge-retrieval-rules.md)、[xhawk/docs/dify-knowledge-retrieval-metrics.md](xhawk/docs/dify-knowledge-retrieval-metrics.md)、[xhawk/docs/dify-knowledge-retrieval-scm-glossary.md](xhawk/docs/dify-knowledge-retrieval-scm-glossary.md) 是 Dify Knowledge Base 的规则/指标/字段解释资料。它们只能解释工具返回，不应替代工具结果生成事实。
- [xhawk/docs/dify-demo-acceptance-checklist.md](xhawk/docs/dify-demo-acceptance-checklist.md) 记录经营会演示验收基线。回答或修改 Dify 相关逻辑时，尤其注意：诊断事实以当前工具返回为准，知识库只解释字段和规则；动作提交只能描述 `SUBMITTED` 回执，不能宣称业务系统已执行完成。

## 当前已完成的开发留痕摘要

[D:\documents\xhawk_agent\xhawk\Development traces\环境搭建和数据层骨架.md](D:\documents\xhawk_agent\xhawk\Development traces\环境搭建和数据层骨架.md)

[D:\documents\xhawk_agent\xhawk\Development traces\MVP模拟数据服务层开发摘要.md](D:\documents\xhawk_agent\xhawk\Development traces\MVP模拟数据服务层开发摘要.md)

[D:\documents\xhawk_agent\xhawk\Development traces\Dify Chatflow画布配置清单开发摘要.md](D:\documents\xhawk_agent\xhawk\Development traces\Dify Chatflow画布配置清单开发摘要.md)

[D:\documents\xhawk_agent\xhawk\Development traces\MVP模拟数据服务层开发摘要.md](D:\documents\xhawk_agent\xhawk\Development traces\MVP模拟数据服务层开发摘要.md)

## 修改时的关键同步点

- 修改 API 请求/响应模型：同步 [xhawk/app/models.py](xhawk/app/models.py)、路由、测试、[xhawk/openapi-tools.yaml](xhawk/openapi-tools.yaml) 和 Dify smoke 文档。
- 修改诊断规则或计算口径：同步 [xhawk/app/diagnostics.py](xhawk/app/diagnostics.py)、相关测试和 Dify Knowledge Retrieval 说明文档。
- 修改 mock 演示数据：同步依赖固定 ID/固定字段的测试、Dify 参数抽取示例和验收清单。常用演示实体包括 `CAT-FRUIT`、`MAT-FR-005`、`ACT-001`、`ACT-002`。
- 修改数据库 schema：同步 [xhawk/db/init/001_create_tables.sql](xhawk/db/init/001_create_tables.sql)、[xhawk/app/orm/ontology.py](xhawk/app/orm/ontology.py)、[xhawk/scripts/verify_db.py](xhawk/scripts/verify_db.py) 和本地开发文档。

## 开发约束

- 先读代码和测试，再修改实现；优先使用现有分层和命名。
- API 层保持在 `app/main.py` 或既有 endpoint 结构中，业务逻辑放到 service/repository 层。
- Pydantic schema 与 ORM model 不要混用：API schema 主要在 `app/models.py`，数据库模型在 `app/orm/`。
- Repository 是重要边界：默认 mock repository 应保持可用；remote/postgres/nebula 路径不要被无意破坏。
- 修改诊断、simulation 或 action submit 行为时，优先补充或更新 `xhawk/tests/` 下的测试。
- 不要提交真实密钥、token、数据库密码或本地私有配置；如需示例配置，优先改 `.env.example`。
- 避免无关重构、全局格式化和批量改名。保持变更小而可验证。
- 项目中已有中文文档和注释，新文档使用 UTF-8 中文；代码标识符、命令、路径保持英文。
- 开发过程的记忆上下文
- 先读代码和测试，再修改实现。
- API 层保持在 `app/api/v1/endpoints/` 结构中，业务逻辑放到 `app/services/` 层。
- Pydantic schema 与 ORM model 不要混用：API schema 主要在 `app/schemas/`，数据库模型在 `app/orm/`。
- **计算函数必须放入 `app/services/method_provider.py`**，不要在 `DiagnosisService` 中直接实现计算逻辑。
- **业务规则必须通过 `RuleResolver` 读取**，不要在代码中硬编码阈值或系数。
- 修改诊断、simulation、calc 或 action submit 行为时，优先补充或更新 `xhawk/tests/` 下的测试。
- 不要提交真实密钥、token、数据库密码或本地私有配置；如需示例配置，优先改 `.env.example`。
- 避免无关重构、全局格式化和批量改名。保持变更小而可验证。
- 项目中已有中文文档和注释，新文档使用 UTF-8 中文；代码标识符、命令、路径保持英文。
- 开发新代码和模块时，在代码和模块中进行必要的中文注释。
- 已完成的开发阶段必须留痕到 `Development traces` 层下，生成 `.md` 文件
