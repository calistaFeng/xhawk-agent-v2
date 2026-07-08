# 项目结构说明

本文档说明当前 MVP 代码分层，帮助后续开发者和 agent 在新增功能时把代码放到合适位置。

## 应用分层

- `app/main.py`：FastAPI 应用组装入口，只负责创建 repository、service 和注册路由。
- `app/api/v1/endpoints/`：HTTP endpoint 层，只做请求参数接收、响应模型声明和异常转换。
- `app/schemas/`：Pydantic API schema，按接口用途拆分：
  - `common.py`：风险等级、状态、证据、动作建议等公共结构。
  - `diagnosis.py`：L1-L5 诊断和 simulation 的请求/响应模型。
  - `calculations.py`：计算工具请求/响应模型。
  - `actions.py`：动作提交请求/响应模型。
- `app/services/`：业务服务层：
  - `diagnostics.py`：L1-L5 诊断编排、风险事件和动作建议生成。
  - `calculations.py`：Dify 工具节点调用的计算服务。
  - `method_provider.py`：不访问数据库的纯计算函数。
- `app/repository/`：数据访问边界，`PostgresGraphRepository` 读取 PostgreSQL 本体镜像；`NebulaGraphQueryRepository` 负责固定图谱关系查询；`NebulaGraphRepository` 实现 `GraphRepository`，用于验证 NebulaGraph 主读路径。
- `app/rule_resolver.py`：本体规则解析器，负责 SKU、品类和全局规则优先级。
- `app/orm/`：SQLAlchemy ORM 模型，服务 PostgreSQL 预留路径和本地验证。
- `app/rules/`：默认规则配置。
- `starship_agent/`：星航者顶层 Agent 的契约与校验模块，包含自己的 `api/`、`schemas/`、`services/`、`prompts/`、`skills/` 和 README。真正的星航者智能执行在 Dify 双 LLM 节点中完成，FastAPI 只提供 `/api/v1/agent/validate-skill-output` 校验接口，不承载后端规划/收敛执行器。`skills/` 是 Skill 唯一维护源，Dify bundle 由 `python -m starship_agent.skills.build_bundle` 同步生成。
- `docs/dify-facing-contract.md`：Dify OpenAPI Tool 依赖的字段契约。
- `docs/service-startup-cheatsheet.md`：本地服务、数据库、Dify smoke test 的可复制启动命令。

## 兼容入口

以下模块保留为历史兼容层，新代码不要继续往里堆实现：

- `app/models.py`：转发到 `app.schemas`。
- `app/diagnostics.py`：转发到 `app.services.diagnostics`。
- `app/calc_service.py`：转发到 `app.services.calculations`。
- `app/method_provider.py`：转发到 `app.services.method_provider`。

这样可以避免已有测试、脚本或 Dify 工具配置因旧导入路径立即失效，同时让新代码逐步收敛到清晰分层。

## 新功能放置建议

- 新增通用业务 API：先在 `app/schemas/` 定义请求/响应，再在 `app/services/` 增加业务方法，最后在 `app/api/v1/endpoints/` 增加路由。
- 新增独立 Agent 契约模块：优先按 `starship_agent/` 的结构创建 `<agent_name>/api`、`schemas`、`services`、`prompts`，共享事实源和计算能力仍通过 `app/` 暴露的稳定接口接入；如果 Agent 执行主体在 Dify，则 FastAPI 只做输出校验和工具契约。
- 新增计算公式：优先放到 `app/services/method_provider.py`，保持函数无数据库访问。
- 新增数据源：实现 `GraphRepository`，并在 `app/main.py` 的 repository 构建逻辑中显式接入。
- 修改 Dify-facing contract：同步更新 `tests/` 和相关文档，避免返回结构悄悄漂移。
