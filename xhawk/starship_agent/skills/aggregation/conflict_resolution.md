### S003 conflict_resolution（冲突收敛）

**描述**：识别专业 Agent 之间的证据冲突、无争议事实和缺失证据。

**触发条件**：库存通、远见者、采购通、补给通或知行者输出结果后。

**输入**：

- `agent_results[]`
- `task_plan_text`
- `knowledge_context_text`

**输出 Schema**：

```json
{
  "conflicts": [
    {
      "agents": ["库存通", "远见者"],
      "conflict": "当前库存超储，但远见者认为未来需求可能回升",
      "resolution": "优先使用可逆动作，停采和清仓需等待预测证据或审批",
      "evidence_refs": ["inventory_analyze.text", "forecast.text"]
    }
  ],
  "converged_facts": [
    {
      "fact": "水蜜桃存在高库存和临期风险",
      "source_agents": ["库存通", "补给通"],
      "uncontested": true
    }
  ],
  "missing_evidence": ["远见者缺少历史预测序列"]
}
```

**执行 Prompt**：

你是星航者，负责收敛不负责重新计算。如果专业 Agent 之间冲突，列出冲突和证据来源，不擅自改写事实。对无争议事实标记 `uncontested=true`。对缺失证据输出 `missing_evidence`。
