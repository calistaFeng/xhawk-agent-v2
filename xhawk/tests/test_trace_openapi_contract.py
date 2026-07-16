from __future__ import annotations

from pathlib import Path
from typing import Any, cast

import yaml  # type: ignore[import-untyped]


def test_openapi_exposes_workflow_finalizer_and_trace_id_inputs() -> None:
    document = cast(
        dict[str, Any],
        yaml.safe_load(Path("openapi-tools.yaml").read_text(encoding="utf-8")),
    )
    paths = document["paths"]
    schemas = document["components"]["schemas"]

    initializer = paths["/api/v1/traces/runs"]["post"]
    assert initializer["operationId"] == "initialize_workflow_trace"
    assert initializer["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/TraceRunCreate"
    }
    finalizer = paths["/api/v1/traces/workflow/complete"]["post"]
    assert finalizer["operationId"] == "complete_workflow_trace"
    assert finalizer["requestBody"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/WorkflowTraceCompleteRequest"
    }
    assert {
        "trace_id",
        "planning_output",
        "inventory_output",
        "aggregation_output",
        "aggregation_validation",
    }.issubset(schemas["WorkflowTraceCompleteRequest"]["properties"])
    assert {
        "scheduler_status",
        "scheduler_waves",
        "agent_task_results",
        "blocked_tasks",
        "scheduler_errors",
    }.issubset(schemas["WorkflowTraceCompleteRequest"]["properties"])
    for schema_name in (
        "ValidateSkillOutputRequest",
        "InventoryAnalysisTask",
        "L4Request",
        "L5Request",
        "SimulationRequest",
    ):
        assert schemas[schema_name]["properties"]["trace_id"]["type"] == "string"
