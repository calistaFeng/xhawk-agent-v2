# xHawk Agent 工作指南

本文档面向在本仓库工作的 AI agent。请优先遵循本文件，再结合用户当前请求和代码上下文执行任务。

## 项目概览

- 项目名称：`xhawk新一代泛供应链决执行平台`
- 技术栈：Python 3.11、FastAPI、Pydantic v2、SQLAlchemy、pytest、ruff、mypy
- 项目总目标：[D:\documents\xhawk_agent\xhawk\Guidance Document\Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md](D:\documents\xhawk_agent\xhawk\Guidance Document\Aquilair 新一代泛供应链决策执行平台 — 智能体技术架构设计方案（基于 Dify 实现）.md)
- 项目当前目标定位：MVP阶段，面向 Dify 的供应链本体查询、诊断和决策服务
- 主应用入口：`xhawk/app/main.py`
- 默认运行模式：`repository_type=mock`
- 核心 API 面：健康检查、快照查询、L1-L5 诊断、simulation、action submit

注意：仓库中存在 `xhawk` 和 `xhwak` 两种拼写。Python 包和主目录使用 `xhawk`；部分数据库、容器和配置值使用 `xhwak`。修改时保持现有命名，不要为了统一拼写而做无关重命名。

## 关键目录

- `xhawk/app/`：FastAPI 应用、业务服务、repository、schemas、ORM、配置
- `xhawk/tests/`：pytest 测试，覆盖诊断服务和 repository contract
- `xhawk/docs/`：本地开发、Dify、知识检索和验收相关文档
- `xhawk/db/init/`：PostgreSQL 初始化 SQL
- `xhawk/infrastructure/docker/`：Dockerfile 与 docker-compose 配置
- `xhawk/scripts/`：本地验证和 smoke test 脚本
- `.agent/`：agent 工作说明和后续 agent 专用配置
- `.agents/`、`.claude/`：已有工具或代理配置目录，除非用户明确要求，不要改动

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

## 开发约束

- 先读代码和测试，再修改实现；优先使用现有分层和命名。
- API 层保持在 `app/main.py` 或既有 endpoint 结构中，业务逻辑放到 service/repository 层。
- Pydantic schema 与 ORM model 不要混用：API schema 主要在 `app/models.py`，数据库模型在 `app/orm/`。
- Repository 是重要边界：默认 mock repository 应保持可用；remote/postgres/nebula 路径不要被无意破坏。
- 修改诊断、simulation 或 action submit 行为时，优先补充或更新 `xhawk/tests/` 下的测试。
- 不要提交真实密钥、token、数据库密码或本地私有配置；如需示例配置，优先改 `.env.example`。
- 避免无关重构、全局格式化和批量改名。保持变更小而可验证。
- 项目中已有中文文档和注释，新文档使用 UTF-8 中文；代码标识符、命令、路径保持英文。

## 业务注意事项

- `repository_type=mock` 是 MVP 和测试默认路径，应始终能独立运行。
- `RemoteOntologyRepository` 当前保留 mock fallback，只有启用 HTTP 时才应访问外部数据平台。
- `repository_type=postgres` 在当前服务中是预留路径，不应误当作默认生产实现。
- L1-L5 诊断、simulation、action submit 是 Dify-facing contract，修改返回结构时必须同步测试和相关文档。
- 沙箱分支机制依赖数据库中的 `branch_id` 与相关唯一索引；调整 SQL 或 ORM 时要核对 `docs/local-dev-setup.md` 和 `db/init/`。
- Redis 宿主机端口是 `6380`，容器内仍是 `6379`。

## 验证策略

- 只改文档：检查路径、命令和链接是否正确即可。
- 改 Python 业务逻辑：至少运行相关 pytest；影响面不清楚时运行完整 `pytest`。
- 改 imports、类型、配置或共享模型：运行 `ruff check .` 和 `mypy .`。
- 改数据库初始化或 ORM：启动 PostgreSQL 后运行 `python scripts/verify_db.py`，必要时重建数据卷。
- 改 Docker 配置：运行对应 `docker compose` 命令验证服务能启动。

## Agent 工作习惯

- 搜索优先用 `rg` 或 `rg --files`。
- 修改文件优先使用最小补丁，保护用户已有改动。
- 在执行可能改变运行环境或删除数据的命令前，先确认风险。
- 如果测试因缺依赖、Docker 未启动或外部服务不可用而无法运行，要在最终回复中明确说明。
- 最终回复应简洁说明改了什么、验证了什么，以及是否有未完成的风险点。
