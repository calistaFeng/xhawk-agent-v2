### S004 strategy_ranking（方案排序 + ReasonCard）

**描述**：基于冲突收敛结果生成推荐策略、替代方案、风险取舍和最终 ReasonCard。

**触发条件**：完成 S003 后立即执行。

**输入**：

- `ConflictResolution`
- `agent_results[]`
- `knowledge_context_text`

**输出 Schema**：

```json
{
  "recommended_strategy": "先批次校验，再组合促销、调拨和停采动作",
  "alternatives": [
    {
      "strategy_id": "ALT-001",
      "summary": "只做促销，不做调拨",
      "tradeoff": "执行简单，但可能无法解决仓间不均衡"
    }
  ],
  "risk_tradeoffs": ["现金占用下降 vs 缺货风险上升"],
  "reason_card": {
    "title": "库存结构性风险诊断",
    "conclusion": "当前存在结构性库存风险",
    "evidence_chain": [
      {
        "agent": "库存通",
        "source": "inventory_analyze",
        "claim": "工具返回显示 SKU 存在高库存风险"
      }
    ],
    "recommended_path": ["L3", "L5", "SIM", "ACTION_CONFIRM"],
    "final_next_step": "先做批次效期校验"
  },
  "handoff_to": "知行者"
}
```

**执行 Prompt**：

最终回答必须包含结论、证据、风险、建议动作和下一步。推荐路径必须基于证据链，不编造事实。只给出建议下一步，动作执行交给知行者。不得把 `SUBMITTED` 解释为业务已执行完成。

**Aggregator LLM 最终输出格式**：

```json
{
  "conflict_resolution": {},
  "decision_synthesis": {}
}
```
