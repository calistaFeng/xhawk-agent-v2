from __future__ import annotations

import json
from typing import Any
from urllib.error import URLError

from fastapi.testclient import TestClient

from xhawk.app.main import app
from xhawk.app.repository import MVP_ONTOLOGY_MAPPING, BatchLot, Category, MockGraphRepository, RemoteOntologyRepository


class _FakeResponse:
    def __init__(self, payload: Any) -> None:
        self._payload = payload

    def __enter__(self) -> "_FakeResponse":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None

    def read(self) -> bytes:
        if isinstance(self._payload, bytes):
            return self._payload
        if isinstance(self._payload, str):
            return self._payload.encode("utf-8")
        return json.dumps(self._payload).encode("utf-8")


class _FakeUrlopen:
    def __init__(self, responder: Any) -> None:
        self.responder = responder
        self.requests: list[Any] = []

    def __call__(self, request: Any, timeout: float) -> _FakeResponse:
        self.requests.append(request)
        result = self.responder(request, timeout)
        if isinstance(result, Exception):
            raise result
        return _FakeResponse(result)


def test_mvp_ontology_mapping_is_explicit() -> None:
    assert MVP_ONTOLOGY_MAPPING == {
        "Category": "ProductCategory",
        "Warehouse": "OrgWarehouse",
        "Sku": "SKU",
        "InventoryPosition": "OnhandInventory",
        "BatchLot": "Lot",
    }


def test_mock_repository_filters_inventory_and_batches() -> None:
    repository = MockGraphRepository()

    positions = repository.inventory_positions(["SH001"])
    assert positions
    assert {position.warehouse_id for position in positions} == {"SH001"}

    lots = repository.batch_lots(sku_ids=["MAT-FR-005"], warehouse_ids=["NJ001"])
    assert [lot.batch_id for lot in lots] == ["BATCH-PEACH-003"]


def test_health_reports_mock_repository_contract() -> None:
    client = TestClient(app)

    response = client.get("/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["repository_type"] == "mock"
    assert body["repository"] == "MockGraphRepository"


def test_remote_repository_uses_mock_fallback_until_http_is_enabled() -> None:
    fallback = MockGraphRepository()
    repository = RemoteOntologyRepository(
        base_url="http://localhost:8000",
        api_key="mock-key",
        tenant_id="T001",
        fallback=fallback,
    )

    assert repository.latest_snapshot_id() == fallback.latest_snapshot_id()
    assert repository.categories() == fallback.categories()
    assert repository.inventory_positions(["SH001"]) == fallback.inventory_positions(["SH001"])


def test_remote_repository_parses_http_payloads_and_headers(monkeypatch: Any) -> None:
    calls: list[str] = []

    def responder(request: Any, timeout: float) -> Any:
        url = request.full_url
        calls.append(url)
        if url.endswith("/api/v1/snapshot/latest?tenant_id=T001"):
            return {"snapshot_id": "SNAP-REMOTE-001"}
        if url.endswith("/api/v1/ontology/categories?tenant_id=T001"):
            return {"items": [{"payload": {"category_id": "CAT-REMOTE", "name": "远程品类"}}]}
        if url.endswith("/api/v1/ontology/warehouses?tenant_id=T001"):
            return {"data": [{"warehouse_id": "WH-REMOTE", "name": "远程仓", "region": "华东"}]}
        if url.endswith("/api/v1/ontology/skus?tenant_id=T001"):
            return {
                "objects": [
                    {
                        "payload": {
                            "sku_id": "SKU-REMOTE",
                            "name": "远程SKU",
                            "category_id": "CAT-REMOTE",
                            "unit_cost": 12.5,
                        }
                    }
                ]
            }
        if url.endswith("/api/v1/ontology/inventory-positions?tenant_id=T001&warehouse_scope=SH001&warehouse_scope=NJ001"):
            return {
                "results": [
                    {
                        "payload": {
                            "sku_id": "SKU-REMOTE",
                            "warehouse_id": "WH-REMOTE",
                            "qty": 123,
                            "daily_sales_qty": 4.5,
                            "in_transit_po_qty": 2,
                        }
                    }
                ]
            }
        if url.endswith(
            "/api/v1/ontology/batch-lots?tenant_id=T001&sku_ids=SKU-REMOTE&warehouse_ids=WH-REMOTE"
        ):
            return [
                {
                    "payload": {
                        "batch_id": "BATCH-REMOTE-001",
                        "sku_id": "SKU-REMOTE",
                        "warehouse_id": "WH-REMOTE",
                        "qty": 88,
                        "remaining_days": 9,
                        "fefo_rank": 1,
                    }
                }
            ]
        if url.endswith("/api/v1/actions/submit?tenant_id=T001"):
            return {"action_receipts": [{"action_id": "ACT-001", "status": "SUBMITTED"}]}
        raise AssertionError(f"Unexpected request URL: {url}")

    fake_urlopen = _FakeUrlopen(responder)
    monkeypatch.setattr("xhawk.app.repository.urlopen", fake_urlopen)

    repository = RemoteOntologyRepository(
        base_url="http://remote.example",
        api_key="secret-key",
        tenant_id="T001",
        fallback=MockGraphRepository(),
        use_http=True,
        timeout_seconds=1.5,
    )

    assert repository.latest_snapshot_id() == "SNAP-REMOTE-001"
    assert repository.categories() == [Category("CAT-REMOTE", "远程品类", "Normal", 1.0, 0.0, 1.0)]
    assert repository.warehouses()[0].warehouse_id == "WH-REMOTE"
    assert repository.skus()[0].sku_id == "SKU-REMOTE"
    positions = repository.inventory_positions(["SH001", "NJ001"])
    assert positions[0].warehouse_id == "WH-REMOTE"
    lots = repository.batch_lots(["SKU-REMOTE"], ["WH-REMOTE"])
    assert [lot.batch_id for lot in lots] == ["BATCH-REMOTE-001"]
    receipts = repository.write_action_receipts([{"action_id": "ACT-001"}])
    assert receipts == [{"action_id": "ACT-001", "status": "SUBMITTED"}]

    first_request = fake_urlopen.requests[0]
    headers = {key.lower(): value for key, value in first_request.headers.items()}
    assert headers["x-tenant-id"] == "T001"
    assert headers["authorization"] == "Bearer secret-key"
    assert "tenant_id=T001" in first_request.full_url


def test_remote_repository_falls_back_on_http_error_or_invalid_payload(monkeypatch: Any) -> None:
    fallback = MockGraphRepository()

    def responder(request: Any, timeout: float) -> Any:
        if request.full_url.endswith("/api/v1/snapshot/latest?tenant_id=T001"):
            raise URLError("boom")
        return {"unexpected": "payload"}

    monkeypatch.setattr("xhawk.app.repository.urlopen", _FakeUrlopen(responder))

    repository = RemoteOntologyRepository(
        base_url="http://remote.example",
        api_key="secret-key",
        tenant_id="T001",
        fallback=fallback,
        use_http=True,
    )

    assert repository.latest_snapshot_id() == fallback.latest_snapshot_id()
    assert repository.categories() == fallback.categories()


def test_remote_repository_posts_action_receipts_when_enabled(monkeypatch: Any) -> None:
    captured: dict[str, Any] = {}

    def responder(request: Any, timeout: float) -> Any:
        captured["method"] = request.method
        captured["body"] = request.data.decode("utf-8") if request.data else None
        captured["url"] = request.full_url
        return {"action_receipts": [{"action_id": "ACT-POST-001", "status": "SUBMITTED"}]}

    monkeypatch.setattr("xhawk.app.repository.urlopen", _FakeUrlopen(responder))

    repository = RemoteOntologyRepository(
        base_url="http://remote.example",
        api_key="secret-key",
        tenant_id="T001",
        fallback=MockGraphRepository(),
        use_http=True,
    )

    receipts = repository.write_action_receipts([{"action_id": "ACT-POST-001", "target": {"sku_id": "SKU-REMOTE"}}])

    assert receipts == [{"action_id": "ACT-POST-001", "status": "SUBMITTED"}]
    assert captured["method"] == "POST"
    assert json.loads(captured["body"]) == {"actions": [{"action_id": "ACT-POST-001", "target": {"sku_id": "SKU-REMOTE"}}]}
    assert captured["url"].endswith("/api/v1/actions/submit?tenant_id=T001")


def test_action_submit_accepts_full_action_payloads() -> None:
    client = TestClient(app)

    response = client.post(
        "/api/v1/actions/submit",
        json={"actions": [{"action_id": "ACT-CONTRACT-001", "target": {"sku_id": "MAT-FR-005"}}]},
    )

    assert response.status_code == 200
    body = response.json()
    assert body["submitted_count"] == 1
    assert body["action_receipts"][0]["action_id"] == "ACT-CONTRACT-001"
    assert body["action_receipts"][0]["status"] == "SUBMITTED"
