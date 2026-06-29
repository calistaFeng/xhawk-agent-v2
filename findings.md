# Findings & Decisions

## Requirements

目标：为 xHawk MVP Chatflow 接入 Dify Knowledge Retrieval，提供诊断规则、指标口径和 SCM 字段的解释性知识库。

## Research Findings

### 现有资源检查
- ✅ 知识库文档完整：三份核心文档已存在
- ✅ Dify DSL 已包含 Knowledge Retrieval 节点配置
- ✅ 会话变量 `knowledge_context_text` 已定义
- ✅ Reason Card 已集成知识库上下文

### 文档状态
- `docs/dify-knowledge-retrieval-rules.md` - L1-L5 诊断规则说明
- `docs/dify-knowledge-retrieval-metrics.md` - 指标口径说明
- `docs/dify-knowledge-retrieval-scm-glossary.md` - SCM 字段词典

### DSL 配置状态
- Knowledge Retrieval 节点位置正确（在 Question Classifier 和 IF/ELSE Tool Router 之间）
- 检索配置参数已设置：Top K=5, Score threshold=0.45
- 需要在 Dify UI 中手动绑定知识库 dataset

## Technical Decisions

| Decision | Rationale |
|----------|-----------|
| 知识库名称定为 `xHawk MVP Explainability` | 与开发摘要和画布配置一致 |
| 使用会话变量 `knowledge_context_text` | 与现有 DSL 结构兼容 |
| 保持现有检索参数 | 0.45 分数阈值和 Top 5 已验证适合 MVP |
| 知识库不覆盖工具返回 | 必须遵守 Source of Truth 原则 |

## Issues Encountered

### Issue 1: Weaviate 版本过低（根本原因）- 已解决 ✅
- **错误信息**: `Weaviate version 1.19.0 is not supported. Please use Weaviate version 1.27.0 or higher`
- **发生场景**: 知识库文档处理/索引时
- **根本原因**: Dify v1.9.2+ 升级了 weaviate-client 到 v4.17.0，要求 Weaviate 服务器版本 ≥ 1.27.0
- **解决方案**: 已完成 Weaviate 升级
  - 修改 docker-compose.yaml 镜像版本从 1.19.0 改为 1.27.0
  - 停止 weaviate 容器
  - 删除旧数据卷（5 个 1.19 版本系统文件）
  - 拉取 1.27.0 镜像并启动
  - 重启 Dify api 和 worker 服务
- **验证结果**:
  - Weaviate 版本：1.27.0（通过 /v1/meta API 确认）
  - gRPC 端口 50051：正常监听
  - HTTP 端口 8080：正常监听
  - Dify API 健康检查：200 OK
  - Schema 迁移：成功完成

### Issue 3: 知识库召回测试返回零条结果 - 已定位根本原因 ✅
- **现象**: 知识库召回测试一条都召回不了
- **根本原因**: 阿里云百炼（DashScope）embedding 模型账户欠费
- **错误信息**:
  ```
  "code": "Arrearage",
  "message": "Access denied, please make sure your account is in good standing.
  For details, see: https://help.aliyun.com/zh/model-studio/error-code#overdue-payment"
  ```
- **诊断证据**:
  1. Weaviate 中有 10+ 个文档分片对象（文档上传成功）
  2. 所有对象的 vector 字段为空（NO VECTOR）
  3. api 日志显示 embedding 调用返回 400 错误，code=Arrearage
  4. 错误链路: retrieval_service.py → vector_factory.py → cached_embedding.py → PluginInvokeError
- **影响**: 没有向量，向量检索无法工作，召回测试必然返回零条
- **不是文档问题**: 三份知识库文档内容正常
- **不是 Weaviate 问题**: Weaviate 1.27.0 运行正常

### 解决方案（二选一）
- **方案 A（推荐）**: 登录阿里云百炼平台充值，确保账户状态正常后重新索引文档
- **方案 B**: 在 Dify 模型供应商中更换 embedding 模型为其他供应商（如 OpenAI、硅基流动等），然后重新索引文档

## Resources

- Knowledge Retrieval 文档位置：`xhawk/docs/dify-knowledge-retrieval-*.md`
- DSL 模板：`xhawk/dify/templates/_xHawk Supply Chain Diagnosis MVP.yml`
- 开发摘要：`xhawk/Development traces/Dify Knowledge Retrieval 资料整理开发摘要.md`
