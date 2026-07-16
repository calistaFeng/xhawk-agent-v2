# Dify 与 xHawk 内网服务器部署及运维手册

本文记录 2026-07-14 至 2026-07-15 在公司内网服务器上部署 Dify 1.15.0 和 xHawk 后端的实际结构、首次部署步骤、日常启动命令、验证方法和已遇到的故障。目标是让维护人员能够明确判断每条命令应在 Windows 本地执行，还是通过 FinalShell/SSH 在 Ubuntu 服务器执行。

> 本文不会记录服务器登录密码、Dify 管理员密码、xHawk API Key、数据库真实密码或其他密钥。示例中的 `<...>` 必须替换为实际值，并通过安全渠道保存。

> 本文根据已执行的服务器日志和当前仓库文件整理，并在本地完成静态检查；生成本文时没有重新连接服务器或执行部署命令。

## 1. 命令执行位置约定

本文使用以下标签：

| 标签                      | 执行位置                        | 典型用途                                           |
| ------------------------- | ------------------------------- | -------------------------------------------------- |
| **[Windows 本地]**  | 开发电脑的 PowerShell           | 打包代码、上传文件、测试内网端口、建立反向代理隧道 |
| **[Ubuntu 服务器]** | FinalShell 或 SSH 登录后的 Bash | Docker、Compose、Nginx、服务启动和日志检查         |
| **[Dify 页面]**     | 浏览器打开 Dify 控制台          | 初始化账号、导入工具、导入 DSL、配置模型和知识库   |

不要把 PowerShell 的反引号续行符 `` ` `` 复制到 Ubuntu，也不要把 Bash 的反斜杠续行符 `\` 复制到 PowerShell。

## 2. 当前部署结果

### 2.1 服务器信息

| 项目           | 当前值                     |
| -------------- | -------------------------- |
| 主机名         | `xhawk`                  |
| 内网 IP        | `192.168.1.150`          |
| 操作系统       | Ubuntu 22.04.4 LTS，x86_64 |
| 内存           | 62 GiB                     |
| 根文件系统     | 约 295 GiB                 |
| Docker         | 29.6.1                     |
| Docker Compose | v5.3.1                     |
| 宿主机 Nginx   | 1.18.0                     |

### 2.2 服务、路径和入口

| 系统        | Compose 项目名 | 服务器目录           | 内部入口           | 同事访问入口                  |
| ----------- | -------------- | -------------------- | ------------------ | ----------------------------- |
| Dify 1.15.0 | `dify-prod`  | `/opt/dify/docker` | `127.0.0.1:8081` | `http://192.168.1.150`      |
| xHawk       | `xhawk-prod` | `/opt/xhawk/xhawk` | `127.0.0.1:8080` | `http://192.168.1.150:8088` |

访问链路如下：

```text
公司内网浏览器
  └─ http://192.168.1.150:80
       └─ 宿主机 Nginx
            └─ 127.0.0.1:8081
                 └─ Dify Compose 项目 dify-prod

Dify xHawk Tool / 公司内网调用方
  └─ http://192.168.1.150:8088
       └─ 宿主机 Nginx（API Key 校验）
            └─ 127.0.0.1:8080
                 └─ xHawk Compose 项目 xhawk-prod
```

### 2.3 必须保持的隔离边界

- Dify 与 xHawk 是两个独立 Compose 项目，不能混用项目名、网络、数据库或 Redis。
- Dify 使用 `--project-name dify-prod`。
- xHawk 使用 `--project-name xhawk-prod --env-file .env.production -f docker-compose.prod.yml`。
- Dify 对外使用端口 `80`，xHawk 对外使用端口 `8088`。
- xHawk FastAPI 的 `8080` 和 Dify 容器 Nginx 的 `8081` 只绑定 `127.0.0.1`，不直接暴露给公司网络。
- xHawk `/health` 公开；其余接口必须携带请求头 `X-XHawk-API-Key`。
- xHawk API Key 保存在服务器 `/root/xhawk-api-key.txt`，权限应为 `600`。不要执行会把它打印到聊天、日志或终端录屏中的命令。

## 3. 高风险命令边界

日常维护不要执行以下命令：

```bash
docker compose down -v
docker volume prune
docker system prune --volumes
```

这些命令可能删除 PostgreSQL、Redis、NebulaGraph 或 Dify 的持久化数据。

普通 `docker compose restart` 不会重新读取修改后的 Compose 配置和环境变量。修改 `.env`、`.env.production` 或 Compose 文件后，应使用 `docker compose up -d` 重新创建受影响容器。

## 4. 首次部署前检查

### 4.1 检查 Windows 到服务器的连通性

**[Windows 本地 PowerShell]**

```powershell
Test-NetConnection 192.168.1.150 -Port 22
```

成功标准：

```text
TcpTestSucceeded : True
```

使用 FinalShell 或 SSH 登录后，后续服务器命令均以普通用户执行；只有安装软件、修改 `/etc` 或读取 `/root` 时才使用 `sudo`。

### 4.2 检查服务器基础环境

**[Ubuntu 服务器]**

```bash
whoami
hostname
cat /etc/os-release
uname -m
free -h
df -h /
ip -br address
ip route
docker --version
docker compose version
sudo systemctl is-active docker
git --version
curl --version | head -n 1
```

检查当前容器和监听端口：

```bash
docker ps -a
docker compose ls
docker network ls
sudo ss -lntp
```

## 5. Docker Hub 代理隧道

公司网络访问 Docker Hub 不稳定时，使用 Windows 本地代理通过 SSH 反向转发到服务器。该隧道只在拉取镜像或构建镜像时需要；正常启动已有镜像不依赖它。

### 5.1 确认 Windows 本地代理端口

当前使用的本地 HTTP 代理端口是 `7897`。

**[Windows 本地 PowerShell]**

```powershell
Test-NetConnection 127.0.0.1 -Port 7897
```

成功标准：`TcpTestSucceeded : True`。

### 5.2 建立反向隧道

**[Windows 本地 PowerShell]**

```powershell
ssh -N `
  -o ExitOnForwardFailure=yes `
  -o ServerAliveInterval=30 `
  -R 7890:127.0.0.1:7897 `
  administrator@192.168.1.150
```

输入 SSH 密钥口令后保持该 PowerShell 窗口打开。窗口关闭后，服务器 `127.0.0.1:7890` 会立即停止监听。

### 5.3 在服务器验证代理

**[Ubuntu 服务器]**

```bash
sudo ss -lntp | grep 7890
```

应看到 `sshd` 监听 `127.0.0.1:7890`。继续验证 Docker Hub：

```bash
curl -x http://127.0.0.1:7890 \
  -I --max-time 20 \
  https://registry-1.docker.io/v2/
```

返回 `HTTP/2 401` 是正确结果，表示已经连到 Docker Registry，但尚未进行镜像仓库身份认证。

### 5.4 Docker daemon 代理配置

当前服务器 Docker daemon 使用：

```text
HTTP_PROXY=http://127.0.0.1:7890
HTTPS_PROXY=http://127.0.0.1:7890
```

查看配置：

**[Ubuntu 服务器]**

```bash
docker info | grep -i proxy
sudo grep -RniE '7890|HTTP_PROXY|HTTPS_PROXY' \
  /etc/systemd/system/docker.service.d \
  /etc/docker \
  /etc/default/docker 2>/dev/null
```

如果 `docker pull` 报错：

```text
proxyconnect tcp: dial tcp 127.0.0.1:7890: connect: connection refused
```

先重新建立 Windows SSH 隧道，不要删除镜像、容器或数据卷。

首次新建 daemon 代理配置时可使用：

**[Ubuntu 服务器，仅首次配置]**

```bash
sudo mkdir -p /etc/systemd/system/docker.service.d

sudo tee /etc/systemd/system/docker.service.d/http-proxy.conf >/dev/null <<'EOF'
[Service]
Environment="HTTP_PROXY=http://127.0.0.1:7890"
Environment="HTTPS_PROXY=http://127.0.0.1:7890"
Environment="NO_PROXY=localhost,127.0.0.1,192.168.0.0/16,172.16.0.0/12"
EOF

sudo systemctl daemon-reload
sudo systemctl restart docker
sudo systemctl show docker --property=Environment
```

> 重启 Docker 会影响正在运行的容器。该操作只应在首次部署或计划维护窗口执行。

## 6. 部署 Dify 1.15.0

### 6.1 下载发行版压缩包

服务器直接 `git clone` Dify 仓库速度很慢，因此使用 GitHub tag 压缩包。

**[Ubuntu 服务器，仅首次部署]**

```bash
export DIFY_VERSION=1.15.0

sudo mkdir -p /opt/dify
sudo chown administrator:administrator /opt/dify

curl -fL --retry 5 --connect-timeout 20 \
  "https://github.com/langgenius/dify/archive/refs/tags/${DIFY_VERSION}.tar.gz" \
  -o "/tmp/dify-${DIFY_VERSION}.tar.gz"

tar -tzf "/tmp/dify-${DIFY_VERSION}.tar.gz" >/dev/null

tar -xzf "/tmp/dify-${DIFY_VERSION}.tar.gz" \
  --strip-components=1 \
  -C /opt/dify

ls /opt/dify/docker
du -sh /opt/dify
```

### 6.2 创建 Dify 环境文件

**[Ubuntu 服务器，仅首次部署]**

```bash
cd /opt/dify/docker
cp .env.example .env
chmod 600 .env
```

编辑文件：

```bash
nano .env
```

至少确认以下公开 URL：

```dotenv
CONSOLE_API_URL=http://192.168.1.150
CONSOLE_WEB_URL=http://192.168.1.150
SERVICE_API_URL=http://192.168.1.150
APP_API_URL=http://192.168.1.150
APP_WEB_URL=http://192.168.1.150
FILES_URL=http://192.168.1.150
NEXT_PUBLIC_SOCKET_URL=ws://192.168.1.150
```

注意：

- `INIT_PASSWORD` 最多 30 个字符。当前部署曾因使用 32 个字符而初始化失败，建议使用不超过 24 个字符的临时初始密码。
- 所有 `*_PORT` 环境变量只能填写整数，例如 `5003`；不要填写 `127.0.0.1:5003`。
- IP 与端口绑定应写在 Compose override 的 `ports` 中。
- 已完成 Dify 初始化后，修改 `INIT_PASSWORD` 不会直接修改现有管理员密码。

验证 URL 配置：

```bash
grep -E \
  '^(CONSOLE_API_URL|CONSOLE_WEB_URL|SERVICE_API_URL|APP_API_URL|APP_WEB_URL|FILES_URL|NEXT_PUBLIC_SOCKET_URL)=' \
  .env
```

### 6.3 限制 Dify 容器端口只监听本机

当前部署通过 Compose override 将 Dify Nginx 和插件端口绑定到 `127.0.0.1`。如果当前目录已有经过验证的 override，请保留原文件并先运行 `docker compose config`，不要重复创建。

示例结构：

**[Ubuntu 服务器，仅首次部署]**

```bash
cd /opt/dify/docker

tee docker-compose.override.yaml >/dev/null <<'EOF'
services:
  nginx:
    ports:
      - "127.0.0.1:8081:80"
      - "127.0.0.1:8443:443"
  plugin_daemon:
    ports:
      - "127.0.0.1:5003:5003"
EOF

docker compose --project-name dify-prod config >/dev/null
```

以 `docker compose config` 的最终结果为准，确认没有把 Dify 的 `80/443/5003` 直接暴露到 `0.0.0.0`。

### 6.4 拉取并启动 Dify

拉取镜像期间保持 Windows 代理隧道运行。

**[Ubuntu 服务器]**

```bash
cd /opt/dify/docker

docker compose --project-name dify-prod pull
docker compose --project-name dify-prod up -d
docker compose --project-name dify-prod ps
```

检查核心日志：

```bash
docker compose --project-name dify-prod \
  logs --tail=200 --no-color \
  api worker web nginx plugin_daemon
```

验证容器入口：

```bash
curl -sS -o /dev/null -w '%{http_code}\n' \
  http://127.0.0.1:8081/console/api/system-features
```

成功标准：`200`。

### 6.5 配置宿主机 Nginx 的 Dify 入口

**[Ubuntu 服务器，仅首次部署]**

```bash
sudo apt update
sudo apt install -y nginx
```

创建配置：

```bash
sudo tee /etc/nginx/sites-available/dify-intranet >/dev/null <<'EOF'
server {
    listen 80 default_server;
    listen [::]:80 default_server;

    server_name _;
    client_max_body_size 100m;

    location / {
        proxy_pass http://127.0.0.1:8081;
        proxy_http_version 1.1;

        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";

        proxy_buffering off;
        proxy_read_timeout 3600s;
        proxy_send_timeout 3600s;
    }
}
EOF
```

启用配置：

```bash
if [ -L /etc/nginx/sites-enabled/default ]; then
  sudo unlink /etc/nginx/sites-enabled/default
fi

sudo ln -sfn \
  /etc/nginx/sites-available/dify-intranet \
  /etc/nginx/sites-enabled/dify-intranet

sudo nginx -t
sudo systemctl restart nginx
sudo systemctl enable nginx
```

验证：

```bash
curl --noproxy '*' \
  -sS -o /dev/null -w '%{http_code}\n' \
  http://192.168.1.150/console/api/system-features
```

成功标准：`200`。

### 6.6 从 Windows 验证 Dify

**[Windows 本地 PowerShell]**

```powershell
Test-NetConnection 192.168.1.150 -Port 80

curl.exe --noproxy "*" -i `
  http://192.168.1.150/console/api/system-features

curl.exe --noproxy "*" -I `
  http://192.168.1.150/install
```

浏览器访问：

```text
http://192.168.1.150
```

## 7. 部署 xHawk 后端

### 7.1 在 Windows 本地打包代码

部署包不能包含 `.env`、真实密钥、Git 历史、本地缓存或大模型文件。

**[Windows 本地 PowerShell]**

```powershell
cd D:\documents\xhawk_agent

$Package = "xhawk-deploy-$(Get-Date -Format yyyyMMdd).tar.gz"

tar -czf $Package `
  --exclude="xhawk/.git" `
  --exclude="xhawk/.env" `
  --exclude="xhawk/.pytest_cache" `
  --exclude="xhawk/.mypy_cache" `
  --exclude="xhawk/.ruff_cache" `
  --exclude="*/__pycache__" `
  --exclude="*/__pycache__/*" `
  --exclude="xhawk/model" `
  --exclude="xhawk/model/*" `
  xhawk

Get-Item $Package | Select-Object FullName, Length, LastWriteTime
```

当前首次部署使用的包名是：

```text
xhawk-deploy-20260714.tar.gz
```

### 7.2 上传部署包

可以使用 FinalShell 文件管理器上传，也可以使用 `scp`。

**[Windows 本地 PowerShell]**

```powershell
scp .\xhawk-deploy-20260714.tar.gz `
  administrator@192.168.1.150:/tmp/
```

### 7.3 在服务器解压

**[Ubuntu 服务器，仅首次部署]**

```bash
sudo mkdir -p /opt/xhawk
sudo chown administrator:administrator /opt/xhawk

mv /tmp/xhawk-deploy-20260714.tar.gz /opt/xhawk/

tar -xzf /opt/xhawk/xhawk-deploy-20260714.tar.gz \
  -C /opt/xhawk

ls -lh /opt/xhawk
ls -lh /opt/xhawk/xhawk
```

最终代码目录必须是：

```text
/opt/xhawk/xhawk
```

### 7.4 生产部署文件

当前生产部署依赖以下服务器文件：

```text
/opt/xhawk/xhawk/.env.production
/opt/xhawk/xhawk/docker-compose.prod.yml
/opt/xhawk/xhawk/infrastructure/docker/Dockerfile.prod
```

这些文件是在服务器部署过程中创建或修正的，当前本地源码包中不包含完整生产版本。因此：

1. 日常启动前不要重新生成或覆盖它们。
2. 迁移服务器前，必须从当前服务器安全备份这三个文件。
3. `.env.production` 含密钥，只能备份到受控安全存储，不能提交到 Git。
4. `docker-compose.prod.yml` 和 `Dockerfile.prod` 应在后续确认无密钥后回补到正式部署资产目录。

检查文件存在：

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

test -s .env.production && echo '.env.production: OK'
test -s docker-compose.prod.yml && echo 'docker-compose.prod.yml: OK'
test -s infrastructure/docker/Dockerfile.prod && echo 'Dockerfile.prod: OK'
```

检查关键约束：

```bash
grep -nE \
  'container_name|127.0.0.1:8080|xhawk-prod-network|xhawk-prod-postgres-data|xhawk-prod-redis-data' \
  docker-compose.prod.yml
```

预期至少包括：

- `xhwak-postgres`；
- `xhwak-redis`；
- `xhawk-nebula-metad`；
- `xhawk-nebula-storaged`；
- `xhawk-nebula-graphd`；
- `xhawk-nebula-console`；
- `xhawk-prod-app`；
- `127.0.0.1:8080:8080`；
- 独立网络 `xhawk-prod-network`；
- 独立持久化卷 `xhawk-prod-postgres-data` 和 `xhawk-prod-redis-data`。

### 7.5 定义 xHawk Compose 命令

每次新开 SSH/FinalShell 终端，都需要重新定义 Bash 数组：

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

XDC=(
  docker compose
  --project-name xhawk-prod
  --env-file .env.production
  -f docker-compose.prod.yml
)
```

之后使用：

```bash
"${XDC[@]}" config >/dev/null
"${XDC[@]}" ps
```

### 7.6 拉取 xHawk 基础设施镜像

保持 Windows 代理隧道运行。

**[Ubuntu 服务器]**

```bash
"${XDC[@]}" pull \
  postgres \
  redis \
  nebula-metad \
  nebula-storaged \
  nebula-graphd \
  nebula-console

docker pull python:3.11-slim
```

### 7.7 构建 xHawk 应用镜像

生产 Dockerfile 必须满足：

- 安装 Python 依赖和 `PyYAML==6.0.2`；
- 包含 `app`、`db`、`scripts`、`ontology`、`inventory_agent`、`starship_agent` 和 `dify`；
- 安装可执行的 Docker CLI，因为 NebulaGraph DDL/投影脚本会调用 `docker exec`；
- `CMD` 使用单行 JSON 数组，不能把 JSON 数组拆成多条 Dockerfile 指令；
- 启动 `app.main:app`，监听 `0.0.0.0:8080`，使用 2 个 worker。

代理隧道可用时构建：

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

docker build \
  --network host \
  --build-arg HTTP_PROXY=http://127.0.0.1:7890 \
  --build-arg HTTPS_PROXY=http://127.0.0.1:7890 \
  --build-arg NO_PROXY=localhost,127.0.0.1,192.168.0.0/16,172.16.0.0/12 \
  -f infrastructure/docker/Dockerfile.prod \
  -t xhawk-backend:2026-07-14 \
  .
```

如果服务器可以直接访问依赖源，则可以省略三个 `--build-arg`。

验证镜像入口和 Python import：

```bash
docker inspect xhawk-backend:2026-07-14 \
  --format '{{.Id}} {{json .Config.Cmd}}'

docker run --rm \
  --entrypoint python \
  xhawk-backend:2026-07-14 \
  -c "import yaml, fastapi, sqlalchemy, inventory_agent, ontology, starship_agent; print('xHawk image imports OK')"

docker run --rm \
  --entrypoint sh \
  xhawk-backend:2026-07-14 \
  -lc 'command -v docker'
```

### 7.8 启动 xHawk 基础设施

**[Ubuntu 服务器]**

```bash
"${XDC[@]}" up -d \
  postgres \
  redis \
  nebula-metad \
  nebula-storaged \
  nebula-graphd \
  nebula-console

"${XDC[@]}" ps
```

继续前应看到 PostgreSQL、Redis、NebulaGraph Metad、Graphd 和 Storaged 为 `healthy`。

NebulaGraph Console 只等待 Graphd 启动，不应等待 Storaged 变成 `healthy`。让 Console 与 Storaged 互相等待会形成启动死锁。

### 7.9 首次初始化 PostgreSQL 和 NebulaGraph

本节只在首次部署、明确重建演示数据或计划刷新图谱时执行。它不是日常启动步骤。

先验证 PostgreSQL：

**[Ubuntu 服务器，仅首次初始化]**

```bash
"${XDC[@]}" run --rm --no-deps app \
  python scripts/verify_db.py
```

按以下固定顺序初始化：

```bash
"${XDC[@]}" run --rm --no-deps app \
  python scripts/seed_demo_ontology.py

"${XDC[@]}" run --rm --no-deps app \
  python scripts/execute_nebula_ddl.py

"${XDC[@]}" run --rm --no-deps app \
  python scripts/execute_nebula_ddl.py \
  ontology/schema/ontology_rule_schema.ngql

"${XDC[@]}" run --rm --no-deps app \
  python scripts/backfill_object_links.py

"${XDC[@]}" run --rm --no-deps app \
  python scripts/project_postgres_to_nebula.py --execute

"${XDC[@]}" run --rm --no-deps app \
  python scripts/project_rules_to_nebula.py --execute

"${XDC[@]}" run --rm --no-deps app \
  python scripts/smoke_nebula_projection.py
```

顺序不能调整：

```text
PostgreSQL seed
  -> 业务 DDL
  -> 规则 DDL
  -> object_link 回填
  -> 业务 TAG/Edge 投影
  -> 规则投影
  -> Smoke Test
```

注意：

- `project_postgres_to_nebula.py` 不带 `--execute` 时只生成 nGQL 文件，不写入 NebulaGraph。
- `project_rules_to_nebula.py` 不带 `--execute` 时也只生成文件。
- DDL 刚执行后如果提示 TAG/Edge 不存在，等待 10 至 15 秒再重试投影，不要删除数据卷。
- 如果出现 `[Errno 2] No such file or directory: 'docker'`，说明应用镜像缺少 Docker CLI。
- 如果 Docker CLI 存在但无法连接 daemon，检查 Compose 是否把 `/var/run/docker.sock` 挂载到 `app` 服务。

### 7.10 启动 FastAPI

**[Ubuntu 服务器]**

```bash
"${XDC[@]}" up -d app
```

等待健康检查：

```bash
for i in $(seq 1 30); do
  STATUS="$(docker inspect xhawk-prod-app \
    --format '{{.State.Health.Status}}' 2>/dev/null || true)"

  echo "xHawk API：${STATUS}"

  [ "${STATUS}" = "healthy" ] && break
  sleep 3
done
```

检查状态和接口：

```bash
"${XDC[@]}" ps
curl -fsS http://127.0.0.1:8080/health
```

健康响应应包含：

```json
{
  "status": "ok",
  "service": "xhawk-graph-query-service",
  "repository_type": "nebula",
  "repository": "NebulaGraphRepository",
  "rule_source": "nebula"
}
```

### 7.11 配置 xHawk API Key 和 Nginx 入口

首次生成 API Key；已有文件时复用，不要覆盖：

**[Ubuntu 服务器，仅首次配置]**

```bash
if sudo test -f /root/xhawk-api-key.txt; then
  XHAWK_API_KEY="$(sudo cat /root/xhawk-api-key.txt)"
else
  XHAWK_API_KEY="$(openssl rand -hex 32)"

  printf '%s\n' "${XHAWK_API_KEY}" |
    sudo tee /root/xhawk-api-key.txt >/dev/null

  sudo chmod 600 /root/xhawk-api-key.txt
fi
```

创建 Nginx 配置：

```bash
sudo tee /etc/nginx/sites-available/xhawk-api >/dev/null <<EOF
server {
    listen 8088 default_server;
    listen [::]:8088 default_server;

    server_name _;
    client_max_body_size 20m;

    location = /health {
        proxy_pass http://127.0.0.1:8080/health;

        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    }

    location / {
        if (\$http_x_xhawk_api_key != "${XHAWK_API_KEY}") {
            return 401;
        }

        proxy_pass http://127.0.0.1:8080;
        proxy_http_version 1.1;

        proxy_set_header Host \$host;
        proxy_set_header X-Real-IP \$remote_addr;
        proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto \$scheme;

        proxy_read_timeout 300s;
        proxy_send_timeout 300s;
    }
}
EOF

unset XHAWK_API_KEY
```

保护并启用配置：

```bash
sudo chown root:www-data /etc/nginx/sites-available/xhawk-api
sudo chmod 640 /etc/nginx/sites-available/xhawk-api

sudo ln -sfn \
  /etc/nginx/sites-available/xhawk-api \
  /etc/nginx/sites-enabled/xhawk-api

sudo nginx -t
sudo systemctl restart nginx
```

确认监听：

```bash
sudo ss -lntp | grep ':8088'
```

验证公开健康检查和未授权拦截：

```bash
curl -fsS http://192.168.1.150:8088/health

curl -sS -o /dev/null -w '%{http_code}\n' \
  http://192.168.1.150:8088/openapi.json
```

第二条应返回 `401`。再从服务器安全读取 Key 验证授权，不打印 Key：

```bash
XHAWK_API_KEY="$(sudo cat /root/xhawk-api-key.txt)"

curl -sS -o /dev/null -w '%{http_code}\n' \
  -H "X-XHawk-API-Key: ${XHAWK_API_KEY}" \
  http://192.168.1.150:8088/openapi.json

unset XHAWK_API_KEY
```

授权请求应返回 `200`。

## 8. 在 Dify 中连接 xHawk

### 8.1 导入 OpenAPI 工具

**[Dify 页面]**

1. 打开 `http://192.168.1.150`。
2. 进入“工具”或“自定义工具”。
3. 导入 xHawk OpenAPI YAML。
4. Server URL 使用 `http://192.168.1.150:8088`。
5. 鉴权方式选择自定义请求头。
6. 请求头名称填写 `X-XHawk-API-Key`。
7. Key 值从服务器 `/root/xhawk-api-key.txt` 通过安全方式取得，不要粘贴到聊天或提交到 Git。

```Shell
 sudo cat /root/xhawk-api-key.txt
```

OpenAPI 定义可使用服务器受保护的 `/openapi.json`，也可以使用已准备的内网版 YAML 文件。直接填写 URL 时必须能配置对应请求头；否则先在可信环境下载 YAML，再在 Dify 页面上传。

### 8.2 导入星航者工作流 DSL

**[Dify 页面]**

导入：

```text
xHawk Starship + Inventory Agent Registry Enterprise.yml
```

导入后逐项检查：

- 模型节点已经选择可用模型；
- Knowledge Retrieval 节点已经绑定知识库；
- xHawk Tool 节点使用刚创建的自定义工具；
- 画布没有红色未配置节点；
- 调试时使用新会话，不复用失败会话。

### 8.3 当前 DSL 已知问题

Dify 1.15.0 要求会话变量 `id` 为 UUID。当前企业版 DSL 中以下 6 个文本 ID 会导致工作流在任何节点开始前失败：

```text
dag-dag_scheduler_state_text
dag-dag_scheduler_status
dag-dag_scheduler_waves_text
dag-agent_task_results_text
dag-dag_blocked_tasks_text
dag-dag_scheduler_errors_text
```

典型错误：

```text
invalid input syntax for type uuid: "dag-dag_scheduler_state_text"
Workflow stream ended without a terminal event
```

第二行只是 Dify 的兜底提示，真正根因是第一行 UUID 类型错误。修复前不要删除 Dify 数据库或数据卷。应从当前已绑定模型、工具和知识库的应用导出 DSL，仅替换上述 6 个 `id`，再导入为新应用。

## 9. 服务器重启后的标准启动流程

正常启动已有服务不需要 Windows 代理隧道。只有缺少镜像、需要 `pull` 或需要重新 `build` 时才建立隧道。

### 9.1 启动 Docker 和 Nginx

**[Ubuntu 服务器]**

```bash
sudo systemctl start docker
sudo systemctl start nginx
sudo systemctl is-active docker
sudo systemctl is-active nginx
```

### 9.2 启动 Dify

**[Ubuntu 服务器]**

```bash
cd /opt/dify/docker
docker compose --project-name dify-prod up -d
docker compose --project-name dify-prod ps
```

### 9.3 启动 xHawk

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

XDC=(
  docker compose
  --project-name xhawk-prod
  --env-file .env.production
  -f docker-compose.prod.yml
)

"${XDC[@]}" up -d
"${XDC[@]}" ps
```

### 9.4 完整健康检查

**[Ubuntu 服务器]**

```bash
curl -fsS http://127.0.0.1:8081/console/api/system-features >/dev/null
echo 'Dify internal: OK'

curl -fsS http://192.168.1.150/console/api/system-features >/dev/null
echo 'Dify intranet: OK'

curl -fsS http://127.0.0.1:8080/health
curl -fsS http://192.168.1.150:8088/health

curl -sS -o /dev/null -w 'xHawk unauthorized check: %{http_code}\n' \
  http://192.168.1.150:8088/openapi.json
```

最后一条应为 `401`。

**[Windows 本地 PowerShell]**

```powershell
Test-NetConnection 192.168.1.150 -Port 80
Test-NetConnection 192.168.1.150 -Port 8088

curl.exe --noproxy "*" -sS `
  http://192.168.1.150/console/api/system-features

curl.exe --noproxy "*" -sS `
  http://192.168.1.150:8088/health
```

## 10. 日常停止和重启

### 10.1 停止 Dify

Dify 是独立 Compose 项目，可以停止该项目的全部服务：

**[Ubuntu 服务器]**

```bash
cd /opt/dify/docker
docker compose --project-name dify-prod stop
```

### 10.2 停止 xHawk

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

XDC=(
  docker compose
  --project-name xhawk-prod
  --env-file .env.production
  -f docker-compose.prod.yml
)

"${XDC[@]}" stop \
  app \
  nebula-console \
  nebula-graphd \
  nebula-storaged \
  nebula-metad \
  redis \
  postgres
```

不要添加 `-v`。

### 10.3 重新创建单个服务

修改 xHawk 环境变量或镜像后：

**[Ubuntu 服务器]**

```bash
"${XDC[@]}" up -d --force-recreate app
"${XDC[@]}" ps app
```

修改 Dify `.env` 或 Compose 后：

```bash
cd /opt/dify/docker
docker compose --project-name dify-prod up -d
docker compose --project-name dify-prod ps
```

## 11. 日志与故障排查

### 11.1 Dify 日志

**[Ubuntu 服务器]**

```bash
cd /opt/dify/docker

docker compose --project-name dify-prod \
  logs --since=10m --tail=500 --no-color \
  api worker web nginx plugin_daemon api_websocket
```

只看错误：

```bash
docker compose --project-name dify-prod \
  logs --since=10m --tail=500 --no-color \
  api worker web nginx plugin_daemon api_websocket \
  2>&1 | grep -iE \
  'error|exception|traceback|failed|timeout|terminal|connection'
```

### 11.2 xHawk 日志

**[Ubuntu 服务器]**

```bash
cd /opt/xhawk/xhawk

XDC=(
  docker compose
  --project-name xhawk-prod
  --env-file .env.production
  -f docker-compose.prod.yml
)

"${XDC[@]}" logs --since=10m --tail=300 --no-color app
```

NebulaGraph：

```bash
docker logs --tail=200 xhawk-nebula-metad
docker logs --tail=200 xhawk-nebula-graphd
docker logs --tail=200 xhawk-nebula-storaged

docker inspect xhawk-nebula-storaged \
  --format '{{range .State.Health.Log}}{{println .End "exit=" .ExitCode .Output}}{{end}}'
```

Storaged 显示 `unhealthy` 时先检查健康检查地址和容器内部状态，不要删除 NebulaGraph 数据卷。

### 11.3 Nginx 检查

**[Ubuntu 服务器]**

```bash
sudo nginx -t
sudo systemctl status nginx --no-pager
sudo ss -lntp | grep -E ':80 |:8088'
sudo tail -n 50 /var/log/nginx/error.log
sudo tail -n 50 /var/log/nginx/access.log
```

如果 `127.0.0.1:8081` 返回 `200`，但 `192.168.1.150` 返回宿主机 Nginx 的 HTML `404`：

1. 检查 `/etc/nginx/sites-enabled/` 的软链接；
2. 运行 `sudo nginx -T` 确认实际加载的 `server`；
3. `sudo nginx -t` 成功后执行 `sudo systemctl restart nginx`；
4. 再次检查 `80` 端口的监听进程。

### 11.4 常用状态快照

**[Ubuntu 服务器]**

```bash
docker compose ls
docker ps --format 'table {{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}'
docker network ls
docker volume ls
df -h /
free -h
```

## 12. 配置与数据备份

### 12.1 必须备份的配置

| 系统  | 文件或目录                                                 | 是否可能包含密钥 |
| ----- | ---------------------------------------------------------- | ---------------- |
| Dify  | `/opt/dify/docker/.env`                                  | 是               |
| Dify  | `/opt/dify/docker/docker-compose.override.yaml`          | 通常否           |
| xHawk | `/opt/xhawk/xhawk/.env.production`                       | 是               |
| xHawk | `/opt/xhawk/xhawk/docker-compose.prod.yml`               | 可能             |
| xHawk | `/opt/xhawk/xhawk/infrastructure/docker/Dockerfile.prod` | 通常否           |
| Nginx | `/etc/nginx/sites-available/dify-intranet`               | 否               |
| Nginx | `/etc/nginx/sites-available/xhawk-api`                   | 是，含 API Key   |
| xHawk | `/root/xhawk-api-key.txt`                                | 是               |

含密钥文件不得提交到 Git、聊天工具或普通共享盘。

### 12.2 查看持久化位置

**[Ubuntu 服务器]**

```bash
cd /opt/dify/docker
docker compose --project-name dify-prod config --volumes

cd /opt/xhawk/xhawk
XDC=(docker compose --project-name xhawk-prod --env-file .env.production -f docker-compose.prod.yml)
"${XDC[@]}" config --volumes

docker volume ls
```

数据库备份和恢复必须在单独的维护窗口设计和验证。不要把复制 Docker volume 目录当成在线热备份。

## 13. 防火墙加固建议

当前部署检查时 UFW 处于 inactive。启用 UFW 存在 SSH 锁定风险，必须先由公司网络管理员确认来源网段，并保持现有 FinalShell 会话不关闭。

已知客户端网段包括：

```text
172.16.4.0/23
192.168.0.0/23
```

确认网段后，建议只允许这些网段访问 `22/80/8088`。操作前先在第二个终端验证 SSH 规则。示例：

**[Ubuntu 服务器，需要网络管理员确认后执行]**

```bash
sudo ufw allow from 172.16.4.0/23 to any port 22 proto tcp
sudo ufw allow from 192.168.0.0/23 to any port 22 proto tcp

sudo ufw allow from 172.16.4.0/23 to any port 80 proto tcp
sudo ufw allow from 192.168.0.0/23 to any port 80 proto tcp

sudo ufw allow from 172.16.4.0/23 to any port 8088 proto tcp
sudo ufw allow from 192.168.0.0/23 to any port 8088 proto tcp

sudo ufw status numbered
```

确认规则无误并在第二个 SSH 会话中验证连接后，才能考虑：

```bash
sudo ufw enable
sudo ufw status verbose
```

## 14. 当前验收状态

截至本文记录时间：

- Dify 1.15.0 容器已经运行，内网 `/console/api/system-features` 返回 `200`。
- 同事可以通过 `http://192.168.1.150` 打开 Dify。
- xHawk PostgreSQL、Redis、NebulaGraph Metad、Graphd、Storaged 和 FastAPI 已健康运行。
- xHawk `/health` 通过 `http://192.168.1.150:8088/health` 可访问。
- xHawk `/openapi.json` 无 Key 返回 `401`，携带正确 Key 返回 `200`。
- Dify 已导入 xHawk OpenAPI 工具。
- 企业版星航者 DSL 已导入，但 6 个会话变量 ID 仍需改为 UUID 后重新导入验证。
- UFW 尚未启用，启用前需要确认公司网段和 SSH 放行策略。

## 15. 日常最短命令清单

### 15.1 服务器启动全部服务

**[Ubuntu 服务器]**

```bash
sudo systemctl start docker
sudo systemctl start nginx

cd /opt/dify/docker
docker compose --project-name dify-prod up -d

cd /opt/xhawk/xhawk
XDC=(docker compose --project-name xhawk-prod --env-file .env.production -f docker-compose.prod.yml)
"${XDC[@]}" up -d

docker compose ls
```

### 15.2 服务器快速验收

**[Ubuntu 服务器]**

```bash
curl -fsS http://192.168.1.150/console/api/system-features >/dev/null
echo 'Dify: OK'

curl -fsS http://192.168.1.150:8088/health
```

### 15.3 Windows 快速验收

**[Windows 本地 PowerShell]**

```powershell
Test-NetConnection 192.168.1.150 -Port 80
Test-NetConnection 192.168.1.150 -Port 8088

Start-Process "http://192.168.1.150"
```

## 16. 相关仓库文档

- [xHawk 本地服务启动与数据库操作手册](service-startup-cheatsheet.md)
- [Dify-facing API Contract](dify-facing-contract.md)
- [Dify 多智能体工作流规范](dify-multi-agent-workflow-spec.md)
- [执行追踪说明](execution-tracing.md)
