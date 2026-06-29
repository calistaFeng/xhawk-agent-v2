# Task Plan: xHawk MVP Knowledge Retrieval 接入

## Goal
为 xHawk MVP Chatflow 接入 Dify Knowledge Retrieval，提供诊断规则、指标口径和 SCM 字段的解释性知识库。

## Current Phase
Phase 1: 验证现有配置和文档完整性
## Phases
### Phase 1: 验证现有配置和文档完整性
- [x] 验证知识库文档完整性
- [x] 检查 Dify DSL 配置状态
- [x] 确认会话变量已定义
- **Status:** completed

### Phase 2: Dify Knowledge Base 配置
- [x] 修复 Weaviate 版本不兼容问题（升级 1.19.0 → 1.27.0）
- [x] 重启 Dify api 和 worker 服务
- [x] 在 Dify Knowledge 页面创建知识库
- [x] 上传三份知识库文档
- [x] 验证知识库文档分片和检索效果
- **Status:** completed

### Phase 3: Dify DSL 配置更新
- [ ] 绑定知识库到 Knowledge Retrieval 节点
- [ ] 验证检索配置参数
- [ ] 确认会话变量正确写入
- **Status:** in_progress

### Phase 4: Knowledge Retrieval 使用边界测试
- [ ] 测试规则解释检索
- [ ] 测试指标口径解释
- [ ] 测试 SCM 字段解释
- [ ] 验证不会覆盖工具返回事实
- **Status:** pending

### Phase 5: 经营会演示验收
- [ ] 执行 6 轮经营会演示回归
- [ ] 验证知识库只补充解释
- [ ] 确认路由和工具调用不变
- **Status:** pending

### Phase 6: 文档更新和验收清单
- [ ] 更新验收清单
- [ ] 补充导入步骤说明
- [ ] 准备 Dify 配置文档
- **Status:** pending
## Decisions Made
| Decision | Rationale |
|----------|-----------|
## Errors Encountered
| Error | Resolution |
|-------|------------|
