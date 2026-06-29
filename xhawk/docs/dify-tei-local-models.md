# Dify Text Embedding Inference 本地模型接入

本文档说明如何把本机已有的 `bge-m3` 和 `bge-reranker-large` 通过 Hugging Face Text Embedding Inference (TEI) 暴露给 Dify，用于 Knowledge Base 的 embedding 和 rerank。

## 1. 本地模型目录

当前约定模型保留在宿主机目录，不提交到 Git，也不打进 Docker 镜像：

```text
D:\documents\xhawk_agent\xhawk\model\bge-m3
D:\documents\xhawk_agent\xhawk\model\bge-reranker-large
```

Docker Compose 会把它们只读挂载到 TEI 容器：

```text
/models/bge-m3
/models/bge-reranker-large
```

## 2. 启动 TEI 服务

从 `xhawk` 目录执行：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml up -d tei-bge-m3 tei-bge-reranker-large
```

端口约定：

| 服务 | 用途 | 宿主机端口 | 容器端口 |
| ---- | ---- | ---------- | -------- |
| `tei-bge-m3` | embedding | `8081` | `80` |
| `tei-bge-reranker-large` | rerank | `8082` | `80` |

确认容器状态：

```powershell
docker ps --filter "name=xhwak-tei"
```

查看日志：

```powershell
docker logs xhwak-tei-bge-m3
docker logs xhwak-tei-bge-reranker-large
```

## 3. 本地接口验证

Embedding 验证：

```powershell
Invoke-RestMethod `
  -Uri http://127.0.0.1:8081/embed `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"inputs":"水蜜桃库存周转天数和临期批次风险"}'
```

Rerank 验证：

```powershell
Invoke-RestMethod `
  -Uri http://127.0.0.1:8082/rerank `
  -Method Post `
  -ContentType "application/json" `
  -Body '{"query":"什么是 need_l5_check","texts":["need_l5_check 表示需要进行批次效期校验。","DII 表示库存周转天数。"]}'
```

成功时，embedding 接口返回向量数组，rerank 接口返回候选文本的相关性分数和排序结果。

## 4. Dify 插件配置

在 Dify 中安装并配置 **Text Embedding Inference** 插件。

Dify 通过 Docker 运行时，插件访问宿主机端口使用：

```text
http://host.docker.internal:8081
http://host.docker.internal:8082
```

如果 Dify 和 TEI 服务在同一个 Docker network 中，也可以使用容器服务名：

```text
http://tei-bge-m3
http://tei-bge-reranker-large
```

推荐配置：

| Dify 配置项 | 值 |
| ----------- | -- |
| Embedding endpoint | `http://host.docker.internal:8081` |
| Embedding model name | `bge-m3` |
| Rerank endpoint | `http://host.docker.internal:8082` |
| Rerank model name | `bge-reranker-large` |

## 5. Knowledge Base 使用方式

1. 在 Dify Knowledge 中创建或打开 `xHawk MVP Explainability`。
2. 选择 `bge-m3` 作为 embedding 模型。
3. 开启 rerank，并选择 `bge-reranker-large`。
4. 导入或重新索引以下文档：
   - `docs/dify-knowledge-retrieval-rules.md`
   - `docs/dify-knowledge-retrieval-metrics.md`
   - `docs/dify-knowledge-retrieval-scm-glossary.md`
5. 在 Preview 中测试：
   - `DII 是什么意思？`
   - `remaining_days 怎么解释？`
   - `need_l5_check=true 时为什么要做批次校验？`

切换 embedding 模型后，已有知识库内容通常需要重新导入或重新索引，否则旧向量仍然来自原 embedding 模型。

## 6. 常见问题

### TEI 启动时报模型格式或 tokenizer 错误

当前本地模型目录中主要是 `pytorch_model.bin`。如果 TEI 日志提示需要 `safetensors`，先不要改 Dify 配置；应补齐或转换模型文件后继续使用相同的挂载路径和 endpoint。

TEI 只支持 fast tokenizer。如果 rerank 模型目录缺少 `tokenizer.json`，可在宿主机执行：

```powershell
python -c "from transformers import AutoTokenizer; p=r'D:\documents\xhawk_agent\xhawk\model\bge-reranker-large'; tok=AutoTokenizer.from_pretrained(p, use_fast=True); tok.save_pretrained(p)"
```

生成后重启 rerank 容器：

```powershell
docker compose -f infrastructure/docker/docker-compose.yml up -d tei-bge-reranker-large
```

### Dify 容器访问不到 TEI

优先检查 Dify 中填写的 endpoint 是否为：

```text
http://host.docker.internal:8081
http://host.docker.internal:8082
```

如果 Dify 部署在 Linux Docker 环境且不支持 `host.docker.internal`，需要把 Dify 和 TEI 放到同一个 Docker network 后使用服务名访问。

### CPU 推理较慢

当前 compose 默认使用 CPU 镜像，目标是先跑通链路。确认本机 NVIDIA GPU 与 Docker GPU 支持可用后，再新增 GPU override compose。
