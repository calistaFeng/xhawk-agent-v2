from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Final
from urllib.error import URLError
from urllib.parse import urlencode, urljoin
from urllib.request import Request, urlopen

MVP_ONTOLOGY_MAPPING: Final[dict[str, str]] = {
    "Category": "ProductCategory",
    "Warehouse": "OrgWarehouse",
    "Sku": "SKU",
    "InventoryPosition": "OnhandInventory",
    "BatchLot": "Lot",
}


@dataclass(frozen=True)
class Category:
    category_id: str
    name: str
    role: str
    role_coeff: float
    target_turnover_days: float
    max_inventory_multiplier: float


@dataclass(frozen=True)
class Warehouse:
    warehouse_id: str
    name: str
    region: str


@dataclass(frozen=True)
class Sku:
    sku_id: str
    name: str
    category_id: str
    lifecycle: str
    lifecycle_coeff: float
    abc_class: str
    is_core: bool
    safety_stock: float
    reorder_point: float
    unit_cost: float
    shelf_life_days: int


@dataclass(frozen=True)
class InventoryPosition:
    sku_id: str
    warehouse_id: str
    qty: float
    daily_sales_qty: float
    in_transit_po_qty: float = 0.0

    @property
    def inventory_value_hint(self) -> float:
        return self.qty


@dataclass(frozen=True)
class BatchLot:
    batch_id: str
    sku_id: str
    warehouse_id: str
    qty: float
    remaining_days: int
    fefo_rank: int


# TODO: MVP本体化诊断数据的读写边界。
class GraphRepository(ABC):
    """MVP本体化诊断数据的读写边界。
    目前仅包含最核心的Ontology数据和动作回执接口，后续可根据需要扩展。
    """

    @abstractmethod
    def latest_snapshot_id(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def categories(self) -> list[Category]:
        raise NotImplementedError

    @abstractmethod
    def warehouses(self) -> list[Warehouse]:
        raise NotImplementedError

    @abstractmethod
    def skus(self) -> list[Sku]:
        raise NotImplementedError

    @abstractmethod
    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        raise NotImplementedError

    @abstractmethod
    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        raise NotImplementedError

    @abstractmethod
    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        raise NotImplementedError


# TODO: HTTP接口适配器
class RemoteOntologyRepository(GraphRepository):
    """预留的HTTP接口适配器，
    专为MVP之后的数据平台集成设计。
    HTTP调用是可选的，因此在MVP运行期间repository_type=remote可以正常工作。"""

    def __init__(
        self,
        base_url: str,
        api_key: str,
        tenant_id: str,
        fallback: GraphRepository | None = None,
        use_http: bool = False,
        timeout_seconds: float = 3.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.tenant_id = tenant_id
        self.fallback = fallback
        self.use_http = use_http
        self.timeout_seconds = timeout_seconds

    def latest_snapshot_id(self) -> str:
        data = self._try_request_json("GET", "/api/v1/snapshot/latest")
        if isinstance(data, dict) and data.get("snapshot_id"):
            return str(data["snapshot_id"])
        return self._fallback().latest_snapshot_id()

    def categories(self) -> list[Category]:
        rows = self._try_collection("/api/v1/ontology/categories", self._parse_category)
        return rows if rows is not None else self._fallback().categories()

    def warehouses(self) -> list[Warehouse]:
        rows = self._try_collection("/api/v1/ontology/warehouses", self._parse_warehouse)
        return rows if rows is not None else self._fallback().warehouses()

    def skus(self) -> list[Sku]:
        rows = self._try_collection("/api/v1/ontology/skus", self._parse_sku)
        return rows if rows is not None else self._fallback().skus()

    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        rows = self._try_collection(
            "/api/v1/ontology/inventory-positions",
            self._parse_inventory_position,
            query={"warehouse_scope": warehouse_scope or []},
        )
        return rows if rows is not None else self._fallback().inventory_positions(warehouse_scope)

    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        rows = self._try_collection(
            "/api/v1/ontology/batch-lots",
            self._parse_batch_lot,
            query={"sku_ids": sku_ids or [], "warehouse_ids": warehouse_ids or []},
        )
        return rows if rows is not None else self._fallback().batch_lots(sku_ids, warehouse_ids)

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        data = self._try_request_json("POST", "/api/v1/actions/submit", payload={"actions": action_payloads})
        if isinstance(data, dict):
            for key in ("action_receipts", "items", "data", "objects", "results"):
                value = data.get(key)
                if isinstance(value, list):
                    return list(value)
        if isinstance(data, list):
            return list(data)
        return self._fallback().write_action_receipts(action_payloads)

    def _fallback(self) -> GraphRepository:
        if self.fallback is None:
            raise RuntimeError("RemoteOntologyRepository requires a fallback when HTTP integration is unavailable.")
        return self.fallback

    def _try_collection(
        self,
        path: str,
        parser: Any,
        query: dict[str, Any] | None = None,
    ) -> list[Any] | None:
        data = self._try_request_json("GET", path, query=query)
        if data is None:
            return None
        items = self._items_from_response(data)
        if items is None:
            return None
        try:
            return [parser(self._payload_from_item(item)) for item in items]
        except (KeyError, TypeError, ValueError):
            return None

    def _try_request_json(
        self,
        method: str,
        path: str,
        payload: dict[str, Any] | None = None,
        query: dict[str, Any] | None = None,
    ) -> Any | None:
        if not self.use_http:
            return None
        url = urljoin(f"{self.base_url}/", path.lstrip("/"))
        normalized_query = {"tenant_id": self.tenant_id, **(query or {})}
        if normalized_query:
            url = f"{url}?{urlencode(normalized_query, doseq=True)}"
        body = json.dumps(payload).encode("utf-8") if payload is not None else None
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Tenant-ID": self.tenant_id,
        }
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(url, data=body, headers=headers, method=method)
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
        except (OSError, TimeoutError, URLError, ValueError):
            return None
        if not raw:
            return None
        try:
            return json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return None

    @staticmethod
    def _items_from_response(data: Any) -> list[Any] | None:
        if isinstance(data, list):
            return data
        if isinstance(data, dict):
            for key in ("items", "data", "objects", "results"):
                value = data.get(key)
                if isinstance(value, list):
                    return value
        return None

    @staticmethod
    def _payload_from_item(item: Any) -> dict[str, Any]:
        if isinstance(item, dict) and isinstance(item.get("payload"), dict):
            return item["payload"]
        if isinstance(item, dict):
            return item
        raise TypeError("Remote ontology item must be a JSON object.")

    @staticmethod
    def _parse_category(payload: dict[str, Any]) -> Category:
        return Category(
            category_id=str(payload["category_id"]),
            name=str(payload["name"]),
            role=str(payload.get("role", "Normal")),
            role_coeff=float(payload.get("role_coeff", 1.0)),
            target_turnover_days=float(payload.get("target_turnover_days", 0.0)),
            max_inventory_multiplier=float(payload.get("max_inventory_multiplier", 1.0)),
        )

    @staticmethod
    def _parse_warehouse(payload: dict[str, Any]) -> Warehouse:
        return Warehouse(
            warehouse_id=str(payload["warehouse_id"]),
            name=str(payload["name"]),
            region=str(payload.get("region", "")),
        )

    @staticmethod
    def _parse_sku(payload: dict[str, Any]) -> Sku:
        return Sku(
            sku_id=str(payload["sku_id"]),
            name=str(payload["name"]),
            category_id=str(payload["category_id"]),
            lifecycle=str(payload.get("lifecycle", "Maturity")),
            lifecycle_coeff=float(payload.get("lifecycle_coeff", 1.0)),
            abc_class=str(payload.get("abc_class", "C")),
            is_core=bool(payload.get("is_core", False)),
            safety_stock=float(payload.get("safety_stock", 0.0)),
            reorder_point=float(payload.get("reorder_point", 0.0)),
            unit_cost=float(payload.get("unit_cost", 0.0)),
            shelf_life_days=int(payload.get("shelf_life_days", 0)),
        )

    @staticmethod
    def _parse_inventory_position(payload: dict[str, Any]) -> InventoryPosition:
        return InventoryPosition(
            sku_id=str(payload["sku_id"]),
            warehouse_id=str(payload["warehouse_id"]),
            qty=float(payload.get("qty", 0.0)),
            daily_sales_qty=float(payload.get("daily_sales_qty", 0.0)),
            in_transit_po_qty=float(payload.get("in_transit_po_qty", 0.0)),
        )

    @staticmethod
    def _parse_batch_lot(payload: dict[str, Any]) -> BatchLot:
        return BatchLot(
            batch_id=str(payload["batch_id"]),
            sku_id=str(payload["sku_id"]),
            warehouse_id=str(payload["warehouse_id"]),
            qty=float(payload.get("qty", 0.0)),
            remaining_days=int(payload.get("remaining_days", 0)),
            fefo_rank=int(payload.get("fefo_rank", 0)),
        )


# TODO: NebulaGraphRepository是为未来的图数据库实现预留的适配器。
class NebulaGraphRepository(GraphRepository):
    """预留的Nebula Graph数据库适配器，
    专为未来的图数据库实现预留。
    """

    def __init__(self) -> None:
        try:
            import nebula3  # noqa: F401
        except ImportError as exc:
            raise RuntimeError("nebula3-python is not installed. Use repository_type=mock for MVP runs.") from exc

    def latest_snapshot_id(self) -> str:
        raise NotImplementedError

    def categories(self) -> list[Category]:
        raise NotImplementedError

    def warehouses(self) -> list[Warehouse]:
        raise NotImplementedError

    def skus(self) -> list[Sku]:
        raise NotImplementedError

    def inventory_positions(self, warehouse_scope: list[str] | None = None) -> list[InventoryPosition]:
        raise NotImplementedError

    def batch_lots(
        self,
        sku_ids: list[str] | None = None,
        warehouse_ids: list[str] | None = None,
    ) -> list[BatchLot]:
        raise NotImplementedError

    def write_action_receipts(self, action_payloads: list[dict]) -> list[dict]:
        raise NotImplementedError


from .mock import MockGraphRepository

__all__ = [
    "BatchLot",
    "Category",
    "GraphRepository",
    "InventoryPosition",
    "MVP_ONTOLOGY_MAPPING",
    "MockGraphRepository",
    "NebulaGraphRepository",
    "RemoteOntologyRepository",
    "Sku",
    "Warehouse",
]
