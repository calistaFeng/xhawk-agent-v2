# 2、MVP 模拟数据服务层开发摘要

## 当前目标

本阶段目标是把 xHawk FastAPI mock 服务打磨成 Dify 可直接导入、可演示、可复测的 MVP 服务层。当前不实现 PostgreSQL Repository，也不直接读取 SCM 物理表；数据底座后续由同事提供接口，服务侧通过 `RemoteOntologyRepository` 接入。

## 已完成事项

1. Repository 入口统一

   - 已删除旧的 `app/repository.py`，避免与 `app/repository/` 包同名冲突。
   - `app/repository/__init__.py` 是唯一公共入口，通过 `__all__` 显式导出核心对象和适配器。
   - `MockGraphRepository` 已迁入 `app/repository/mock.py`。
   - `app/mock_data.py` 保留为兼容转发，旧导入路径暂时仍可用。
2. MVP 本体映射

   - `Category` -> `ProductCategory`
   - `Warehouse` -> `OrgWarehouse`
   - `Sku` -> `SKU`
   - `InventoryPosition` -> `OnhandInventory`
   - `BatchLot` -> `Lot`
3. 数据源策略

   - 默认 `repository_type=mock`。
   - `repository_type=remote` 已可启动，当前默认使用 mock fallback。
   - `RemoteOntologyRepository` 已预留同步 HTTP 调用框架，可通过 `remote_repository_http_enabled=true` 打开真实 HTTP 调用。
   - `repository_type=postgres` 暂不进入 MVP 主链路。
4. Dify 工具契约

   - `openapi-tools.yaml` 已覆盖 `latest_snapshot`、L1-L5、simulation、actions submit。
   - L1-L5、simulation、actions submit 已补常用请求 examples。
   - `/health` 返回当前 repository 类型和实现类，便于联调时确认数据源。
5. 验证状态

   - `python -m pytest tests -v` 已覆盖 L1-L5、simulation、submit action、Repository contract。
   - FastAPI smoke test 已覆盖 `/health`、L1-L5、`/api/v1/simulation/run` 和 `/api/v1/actions/submit`。

## 本轮新增联调材料

- `dify-setup-guide.md`：Dify 导入、Chatflow 节点、变量和演示话术。
- `docs/dify-smoke-test.md`：本地 HTTP smoke test 步骤、curl 示例和成功判定。
- `scripts/smoke_dify_tools.ps1`：PowerShell 自动 smoke test 脚本。

## 当前边界

MVP 的稳定合同是 HTTP API，而不是 PostgreSQL、NebulaGraph 或 SCM 物理表。Dify 只调用 xHawk FastAPI 服务，不直接生成 SQL/nGQL，也不直接访问底层数据源。

## 下一步建议

1. 在 Dify 中导入 `openapi-tools.yaml`。
2. 按 `dify-setup-guide.md` 搭建第一版 Chatflow。
3. 用 `docs/dify-smoke-test.md` 的话术跑完整演示链路。
4. 等数据底座接口契约确定后，再把 `RemoteOntologyRepository` 从 fallback 切到真实 HTTP。
