# Docker 部署 NebulaGraph 环境变量开发摘要

## 背景

`docker-compose.yml` 中的 `app` 服务原先只配置了 PostgreSQL 和 Redis 连接，未显式声明 `REPOSITORY_TYPE=nebula`、`RULE_SOURCE=nebula` 以及 NebulaGraph 查询连接参数，导致 compose 部署时无法直接按当前在线图谱主读路径运行。

## 本次变更

- 在 `infrastructure/docker/docker-compose.yml` 的 `app` 服务中补齐 NebulaGraph 运行环境变量：
  - `REPOSITORY_TYPE=nebula`
  - `RULE_SOURCE=nebula`
  - `TENANT_ID=T001`
  - `DEFAULT_SNAPSHOT_ID=SNAP-20260702-POSTGRES-REALISTIC`
  - `NEBULA_GRAPH_SPACE=xhawk_ontology`
  - `NEBULA_CONSOLE_CONTAINER=xhawk-nebula-console`
  - `NEBULA_GRAPH_ADDR=nebula-graphd`
  - `NEBULA_GRAPH_PORT=9669`
  - `NEBULA_USER=root`
  - `NEBULA_PASSWORD=nebula`
- 将 `app` 服务依赖补充为等待 `nebula-console` 启动，避免应用启动时图谱 console 容器尚未可用。
- 为 `app` 服务挂载 `/var/run/docker.sock`，匹配当前 `NebulaGraphQueryRepository` 通过 `docker exec xhawk-nebula-console nebula-console` 执行固定只读 nGQL 模板的实现方式。
- 在 `infrastructure/docker/Dockerfile` 中安装 `docker.io`，让应用容器内具备 Docker CLI。

## 验证方式

- 使用 `docker compose -f xhawk/infrastructure/docker/docker-compose.yml config` 检查 compose 配置可解析。
- 实际端到端验证仍需在 NebulaGraph schema 和投影数据初始化完成后启动 compose，并访问 `/health` 与诊断接口。