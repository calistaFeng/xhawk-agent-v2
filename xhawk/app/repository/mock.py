from __future__ import annotations

from datetime import UTC, datetime

from . import BatchLot, Category, GraphRepository, InventoryPosition, Sku, Warehouse


# TODO: MVP阶段的本体化诊断数据提供的模拟实现
class MockGraphRepository(GraphRepository):
    """Small ontology-shaped data set for the Dify MVP demo."""

    def __init__(self) -> None:
        # 初始化模拟数据
        self._snapshot_id = "SNAP-20260608-MOCK"
        self._categories = [
            Category("CAT-MEAT", "肉类原料", "Star", 1.3, 5.0, 8.0),
            Category("CAT-FRUIT", "水果", "Watch", 0.8, 4.0, 7.0),
            Category("CAT-VEG", "蔬菜", "Normal", 1.0, 3.0, 6.0),
        ]
        self._warehouses = [
            Warehouse("SH001", "上海仓", "华东"),
            Warehouse("NJ001", "南京仓", "华东"),
            Warehouse("HZ001", "杭州仓", "华东"),
            Warehouse("SZ001", "苏州仓", "华东"),
        ]
        self._skus = [
            Sku("MAT-ME-001", "五花肉", "CAT-MEAT", "Growth", 1.05, "A", True, 120, 180, 32, 90),
            Sku("MAT-ME-002", "鸡腿肉", "CAT-MEAT", "Growth", 1.05, "B", False, 80, 120, 22, 90),
            Sku("MAT-ME-003", "牛腩", "CAT-MEAT", "Maturity", 1.0, "A", True, 497, 650, 45, 90),
            Sku("MAT-ME-004", "猪排骨", "CAT-MEAT", "Maturity", 1.0, "C", False, 70, 120, 38, 90),
            Sku("MAT-ME-005", "羊肉卷", "CAT-MEAT", "Decline", 0.8, "C", False, 60, 100, 52, 120),
            Sku("MAT-FR-001", "红富士苹果", "CAT-FRUIT", "Maturity", 1.0, "A", True, 180, 250, 8, 45),
            Sku("MAT-FR-002", "香蕉", "CAT-FRUIT", "Maturity", 1.0, "A", True, 160, 220, 5, 7),
            Sku("MAT-FR-003", "巨峰葡萄", "CAT-FRUIT", "Growth", 1.05, "B", True, 100, 150, 12, 10),
            Sku("MAT-FR-004", "橙子", "CAT-FRUIT", "Maturity", 1.0, "C", False, 80, 120, 7, 30),
            Sku("MAT-FR-005", "水蜜桃", "CAT-FRUIT", "Decline", 0.8, "C", False, 90, 130, 10, 7),
            Sku("MAT-VE-001", "白萝卜", "CAT-VEG", "Maturity", 1.0, "C", False, 100, 180, 3, 20),
            Sku("MAT-VE-002", "胡萝卜", "CAT-VEG", "Decline", 0.8, "C", False, 90, 160, 4, 20),
            Sku("MAT-VE-003", "菠菜", "CAT-VEG", "Growth", 1.05, "A", True, 80, 130, 6, 5),
            Sku("MAT-VE-004", "土豆", "CAT-VEG", "Maturity", 1.0, "B", True, 120, 180, 2.5, 40),
        ]
        # 职位
        self._positions = [
            InventoryPosition("MAT-ME-001", "SH001", 260, 50, 50),
            InventoryPosition("MAT-ME-001", "NJ001", 220, 45, 0),
            InventoryPosition("MAT-ME-002", "SH001", 2600, 45, 300),
            InventoryPosition("MAT-ME-002", "NJ001", 1000, 35, 0),
            InventoryPosition("MAT-ME-003", "SH001", 220, 80, 0),
            InventoryPosition("MAT-ME-003", "NJ001", 272, 70, 120),
            InventoryPosition("MAT-ME-004", "SH001", 1500, 25, 0),
            InventoryPosition("MAT-ME-004", "NJ001", 700, 18, 0),
            InventoryPosition("MAT-ME-005", "SH001", 2300, 9, 0),
            InventoryPosition("MAT-ME-005", "NJ001", 520, 7, 0),
            InventoryPosition("MAT-FR-001", "SH001", 1600, 180, 0),
            InventoryPosition("MAT-FR-001", "NJ001", 1200, 150, 0),
            InventoryPosition("MAT-FR-002", "SH001", 900, 260, 100),
            InventoryPosition("MAT-FR-002", "NJ001", 650, 220, 0),
            InventoryPosition("MAT-FR-003", "SH001", 800, 80, 50),
            InventoryPosition("MAT-FR-003", "NJ001", 550, 70, 0),
            InventoryPosition("MAT-FR-004", "SH001", 9000, 70, 0),
            InventoryPosition("MAT-FR-004", "NJ001", 4992, 65, 0),
            InventoryPosition("MAT-FR-005", "SH001", 7600, 25, 0),
            InventoryPosition("MAT-FR-005", "NJ001", 6000, 18, 0),
            InventoryPosition("MAT-VE-001", "SH001", 58000, 80, 1200),
            InventoryPosition("MAT-VE-001", "NJ001", 26241, 55, 0),
            InventoryPosition("MAT-VE-002", "SH001", 26000, 70, 300),
            InventoryPosition("MAT-VE-002", "NJ001", 15985, 50, 0),
            InventoryPosition("MAT-VE-003", "SH001", 700, 90, 0),
            InventoryPosition("MAT-VE-003", "NJ001", 280, 80, 0),
            InventoryPosition("MAT-VE-004", "SH001", 2200, 210, 0),
            InventoryPosition("MAT-VE-004", "NJ001", 1800, 190, 0),
        ]
        # 批次
        self._batches = [
            BatchLot("BATCH-PEACH-001", "MAT-FR-005", "SH001", 230, 2, 1),
            BatchLot("BATCH-PEACH-002", "MAT-FR-005", "SH001", 580, 4, 2),
            BatchLot("BATCH-PEACH-003", "MAT-FR-005", "NJ001", 250, 3, 1),
            BatchLot("BATCH-BEEF-001", "MAT-ME-003", "SH001", 120, 79, 1),
            BatchLot("BATCH-BEEF-002", "MAT-ME-003", "SH001", 100, 18, 2),
            BatchLot("BATCH-SPINACH-001", "MAT-VE-003", "SH001", 150, 1, 1),
            BatchLot("BATCH-SPINACH-002", "MAT-VE-003", "SH001", 550, 4, 2),
        ]
        self._action_receipts: list[dict] = []

    def latest_snapshot_id(self) -> str:
        """返回最新的快照ID，模拟实现中使用固定值"""
        return self._snapshot_id

    def categories(self) -> list[Category]:
        return list(self._categories)

    def warehouses(self) -> list[Warehouse]:
        return list(self._warehouses)

    def skus(self) -> list[Sku]:
        return list(self._skus)

    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        if not warehouse_scope:
            return list(self._positions)
        scope = set(warehouse_scope)
        return [position for position in self._positions if position.warehouse_id in scope]

    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        sku_scope = set(sku_ids or [])
        warehouse_scope = set(warehouse_ids or [])
        lots = self._batches
        if sku_scope:
            lots = [lot for lot in lots if lot.sku_id in sku_scope]
        if warehouse_scope:
            lots = [lot for lot in lots if lot.warehouse_id in warehouse_scope]
        return list(lots)

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        now = datetime.now(UTC).isoformat()
        receipts = []
        for index, payload in enumerate(action_payloads, start=1):
            action_id = payload.get("action_id") or f"ACT-SUBMITTED-{len(self._action_receipts) + index:04d}"
            receipt = {
                "action_id": action_id,
                "status": "SUBMITTED",
                "submitted_at": now,
                "target_system": "ActionCenter",
            }
            receipts.append(receipt)
        self._action_receipts.extend(receipts)
        return receipts
