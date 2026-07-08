# xHawk Agent 工作指南

本文档面向在本仓库工作的 AI agent。请优先遵循本文件，再结合用户当前请求和代码上下文执行任务。

## 项目概览

- 项目名称：`xhawk新一代泛供应链决策执行平台`
- 技术栈：Python 3.11、FastAPI、Pydantic v2、SQLAlchemy、pytest、ruff、mypy
- 项目总目标：项目根目录下 `xhawk/Guidance Document/Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md`
- 项目当前目标定位：阶段1已完成（计算解耦+规则外置），阶段2多智能体编排待启动
- 主应用入口：`xhawk/app/main.py`
- 核心 API 面：健康检查、快照查询、L1-L5 诊断、simulation、action submit、calc（计算工具端点）

注意：仓库中存在 `xhawk` 和 `xhwak` 两种拼写。Python 包和主目录使用 `xhawk`；部分数据库、容器和配置值使用 `xhwak`。修改时保持现有命名，不要为了统一拼写而做无关重命名。

## 关键目录

- `xhawk/app/`：FastAPI 应用、业务服务、repository、schemas、ORM、配置
  - `app/api/v1/endpoints/`：API 端点路由（diagnosis.py、calc.py、actions.py）
  - `app/services/`：业务服务层（diagnostics.py、calculations.py、method_provider.py）
  - `app/repository/`：数据访问层（postgres.py、nebula.py）
  - `app/schemas/`：Pydantic schema（diagnosis.py、calculations.py、actions.py、common.py）
  - `app/rules/`：规则配置文件（default_ontology_rules.json）
  - `app/orm/`：SQLAlchemy ORM 模型
  - `app/core/`：核心配置（config.py、database.py）
- `xhawk/tests/`：pytest 测试，覆盖诊断服务、repository contract、计算服务
- `xhawk/docs/`：本地开发、Dify、知识检索、验收、多智能体边界相关文档
- `xhawk/db/init/`：PostgreSQL 初始化 SQL
- `xhawk/infrastructure/docker/`：Dockerfile 与 docker-compose 配置
- `xhawk/scripts/`：本地验证和 smoke test 脚本
- `.agents/`、`.claude/`：已有工具或代理配置目录，除非用户明确要求，不要改动
- `xhawk/Guidance Document`：项目业务背景、实现目标等指导文档
- `xhawk/Development traces`：项目开发各阶段留痕文档

## 常用命令

从仓库根目录进入项目目录：

```powershell
cd xhawk
```

安装依赖和本地包：

```powershell
pip install -r requirements.txt
pip install -e .
```

运行测试：

```powershell
pytest
```

代码质量检查：

```powershell
ruff check .
mypy .
```

启动本地 API 服务：

```powershell
uvicorn app.main:app --host 0.0.0.0 --port 8080 --reload
```

启动 PostgreSQL 和 Redis：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml up -d postgres redis
```

验证数据库：

```powershell
python scripts/verify_db.py
```

## 架构分层与职责

### 分层原则

项目采用清晰的分层架构，各层职责明确：

| 层级 | 目录 | 职责 |
| --- | --- | --- |
| API 层 | `app/api/v1/endpoints/` | HTTP 适配、参数校验、路由注册 |
| Schema 层 | `app/schemas/` | Pydantic 请求/响应模型定义 |
| Service 层 | `app/services/` | 业务编排、诊断逻辑、计算服务 |
| Method Provider | `app/services/method_provider.py` | 原子计算函数库（库存金额、周转、DII、调拨净收益等） |
| Rule Engine | `app/rule_resolver.py` + `app/rules/` | 规则加载、三级覆盖（GLOBAL/CATEGORY/SKU）、规则解析 |
| Repository 层 | `app/repository/` | 数据访问抽象、PostgreSQL 事实源、NebulaGraph 只读图查询 |
| ORM 层 | `app/orm/` | PostgreSQL ORM 模型定义 |

### 计算与规则解耦

**核心设计原则：所有计算方法和业务规则必须与诊断服务解耦**，以支持后续针对不同客户的定制化修改。

- **计算解耦**：`MethodProvider` 提供纯函数式计算接口，`DiagnosisService` 通过调用这些函数实现诊断逻辑
- **规则解耦**：`RuleResolver` 从 JSON 文件加载规则，支持 GLOBAL/CATEGORY/SKU 三级覆盖，规则变更无需修改代码
- **定制化支持**：不同客户可通过替换 `method_provider.py` 中的计算函数或修改规则配置文件实现差异化

## 开发约束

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
- 已完成的开发阶段必须留痕到 `Development traces` 层下，生成 `.md` 文件。

## 业务注意事项

- `repository_type=postgres` 已实现可用，可通过环境变量切换数据源。
- `repository_type=postgres` 是运行时事实数据源路径；NebulaGraph 通过只读图查询 adapter 接入。不要恢复旧演示数据源运行路径。
- L1-L5 诊断、simulation、action submit、calc 是 Dify-facing contract，修改返回结构时必须同步测试和相关文档。
- 规则文件 `app/rules/default_ontology_rules.json` 包含 32 条业务规则，支持 GLOBAL/CATEGORY/SKU 三级覆盖。
- 沙箱分支机制依赖数据库中的 `branch_id` 与相关唯一索引；调整 SQL 或 ORM 时要核对 `docs/local-dev-setup.md` 和 `db/init/`。
- Redis 宿主机端口是 `6380`，容器内仍是 `6379`。

## 验证策略

- 只改文档：检查路径、命令和链接是否正确即可。
- 改 Python 业务逻辑：至少运行相关 pytest；影响面不清楚时运行完整 `pytest`。
- 改 imports、类型、配置或共享模型：运行 `ruff check .` 和 `mypy .`。
- 改数据库初始化或 ORM：启动 PostgreSQL 后运行 `python scripts/verify_db.py`，必要时重建数据卷。
- 改规则配置：修改 `default_ontology_rules.json` 后，运行 `pytest` 验证诊断结果是否按预期变化。
- 改计算方法：修改 `method_provider.py` 后，运行相关测试和 calc 端点 smoke 验证。
- 改 Docker 配置：运行对应 `docker compose` 命令验证服务能启动。

## Agent 工作习惯

- 搜索优先用 `rg` 或 `rg --files`。
- 修改文件优先使用最小补丁，保护用户已有改动。
- 在执行可能改变运行环境或删除数据的命令前，先确认风险。
- 如果测试因缺依赖、Docker 未启动或外部服务不可用而无法运行，要在最终回复中明确说明。
- 最终回复应简洁说明改了什么、验证了什么，以及是否有未完成的风险点。
