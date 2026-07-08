"""用 NebulaGraph 主读路径跑 FastAPI 层 smoke test。"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

os.environ["REPOSITORY_TYPE"] = "nebula"
os.environ.setdefault("DEFAULT_SNAPSHOT_ID", "SNAP-20260702-POSTGRES-REALISTIC")

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

from app.main import app


def main() -> int:
    """验证 API 层能通过 NebulaGraphRepository 读取补齐后的事实对象。"""
    _configure_console()
    client = TestClient(app)

    health = _json(client.get("/health"))
    _require(health["repository_type"] == "nebula", f"repository_type 不是 nebula: {health}")
    _require(health["repository"] == "NebulaGraphRepository", f"repository 不是 NebulaGraphRepository: {health}")
    print("✓ /health -> NebulaGraphRepository")

    inventory = _json(client.get("/api/v1/graph/data/inventory-positions", params={"warehouse_id": "SH001"}))
    _require_any(
        inventory["inventory_positions"],
        lambda item: item["sku_id"] == "MAT-FR-005" and item["quantity"] == 7600.0,
        "inventory_positions 未读到 MAT-FR-005@SH001",
    )
    print("✓ API 读取 OnhandInventory")

    batches = _json(client.get("/api/v1/graph/data/batch-lots", params={"sku_id": "MAT-FR-005"}))
    _require_any(
        batches["batch_lots"],
        lambda item: item["batch_id"] == "BATCH-PEACH-001" and item["warehouse_id"] == "SH001",
        "batch_lots 未读到 BATCH-PEACH-001",
    )
    print("✓ API 读取 BatchLot")

    prices = _json(client.get("/api/v1/graph/data/purchase-prices", params={"sku_id": "MAT-FR-005"}))
    _require_any(
        prices["purchase_prices"],
        lambda item: item["price_id"] == "PP-006" and item["unit_price"] == 10.0,
        "purchase_prices 未读到 PP-006",
    )
    print("✓ API 读取 SKUCost")

    amounts = _json(client.get("/api/v1/graph/data/inventory-amounts", params={"warehouse_id": "SH001"}))
    _require_any(
        amounts["inventory_amounts"],
        lambda item: item["amount_id"] == "IA-003"
        and item["amount"] == 76000.0
        and str(item["snapshot_date"]).startswith("2026-07-02"),
        "inventory_amounts 未读到 IA-003 或 snapshot_date 不正确",
    )
    print("✓ API 读取 CostFinance")

    warehouse_inventories = _json(client.get("/api/v1/graph/data/warehouse-inventories", params={"warehouse_id": "SH001"}))
    _require_any(
        warehouse_inventories["warehouse_inventories"],
        lambda item: item["sku_id"] == "MAT-FR-005" and item["quantity"] == 7600.0,
        "warehouse_inventories 未读到 MAT-FR-005@SH001",
    )
    print("✓ API 读取 WMS 库存视图")

    l1 = _json(client.post("/api/v1/diagnosis/l1", json={}))
    _require(l1["total_inventory_value"] > 0, "L1 诊断未读到库存金额")
    print("✓ L1 诊断走 Nebula 主读路径")

    l5 = _json(client.post("/api/v1/diagnosis/l5", json={"sku_ids": ["MAT-FR-005"]}))
    _require(l5["corrections"], "L5 诊断未读到批次库存")
    print("✓ L5 诊断走 Nebula 主读路径")

    summary = _json(client.get("/api/v1/graph/warehouse-summary", params={"warehouse_id": "SH001"}))
    _require(summary["warehouse_summaries"][0]["total_inventory_amount"] > 0, "仓库摘要未读到成本/金额")
    print("✓ 仓库摘要走 Nebula 成本/金额读取路径")

    print("✓ NebulaGraph API smoke test 通过")
    return 0


def _json(response: Any) -> dict[str, Any]:
    if response.status_code != 200:
        raise RuntimeError(f"API 请求失败: {response.status_code} {response.text[:1000]}")
    payload = response.json()
    if not isinstance(payload, dict):
        raise RuntimeError(f"API 返回非对象 JSON: {payload!r}")
    return payload


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def _require_any(items: list[dict[str, Any]], predicate: Any, message: str) -> None:
    if not any(predicate(item) for item in items):
        raise RuntimeError(f"{message}: {items[:5]}")


def _configure_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            reconfigure(encoding="utf-8", errors="replace")


if __name__ == "__main__":
    raise SystemExit(main())
