import json
import logging
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from warehouse_optimizer.api.app import create_app
from warehouse_optimizer.api.logging import JsonFormatter
from warehouse_optimizer.api.routes import forecast_service, training_horizon
from warehouse_optimizer.api.settings import Settings

# --- system -------------------------------------------------------------------


def test_health(client: TestClient) -> None:
    r = client.get("/health", headers={"X-Request-ID": "abc123"})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["uptime_s"] >= 0
    assert r.headers["X-Request-ID"] == "abc123"


def test_request_id_is_generated_or_sanitised(client: TestClient) -> None:
    assert len(client.get("/health").headers["X-Request-ID"]) == 32
    forged = client.get("/health", headers={"X-Request-ID": "x" * 500})
    assert len(forged.headers["X-Request-ID"]) == 32


def test_lowercase_log_level_is_accepted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WO_LOG_LEVEL", "debug")
    monkeypatch.setenv("WO_LOG_FORMAT", "TEXT")
    s = Settings()
    assert (s.log_level, s.log_format) == ("DEBUG", "text")


def test_openapi_documents_all_endpoints(client: TestClient) -> None:
    paths = client.get("/openapi.json").json()["paths"]
    for path in ("/health", "/optimize-route", "/forecast", "/benchmarks", "/warehouse"):
        assert path in paths
    assert client.get("/docs").status_code == 200


def test_docs_work_behind_the_api_prefix(client: TestClient) -> None:
    direct = client.get("/openapi.json").json()
    assert "servers" not in direct
    proxied = client.get("/openapi.json", headers={"X-Forwarded-Prefix": "/api"}).json()
    assert proxied["servers"] == [{"url": "/api"}]
    assert "/api/openapi.json" in client.get("/docs", headers={"X-Forwarded-Prefix": "/api"}).text
    assert (
        "'/openapi.json'" in client.get("/docs").text
        or '"/openapi.json"' in client.get("/docs").text
    )
    assert client.get("/redoc").status_code == 200
    # Malformed prefixes are ignored.
    bad = client.get("/openapi.json", headers={"X-Forwarded-Prefix": "javascript:alert(1)"})
    assert "servers" not in bad.json()


def test_invalid_warehouse_config_fails_at_startup(tmp_path: Path) -> None:
    bad = tmp_path / "bad.yaml"
    bad.write_text("aisles: 3\n", encoding="utf-8")
    app = create_app(Settings(log_format="text", warehouse_config=bad))
    with pytest.raises(ValueError, match="invalide"), TestClient(app):
        pass


def test_cors_origins_from_env(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("WO_CORS_ORIGINS", "http://a.test, http://b.test")
    settings = Settings()
    assert settings.cors_origins == ["http://a.test", "http://b.test"]
    with TestClient(create_app(settings.model_copy(update={"log_format": "text"}))) as c:
        r = c.get("/health", headers={"Origin": "http://a.test"})
        assert r.headers["access-control-allow-origin"] == "http://a.test"


def test_json_log_format() -> None:
    record = logging.makeLogRecord(
        {"name": "x", "levelname": "INFO", "msg": "request", "status": 200, "path": "/health"}
    )
    payload = json.loads(JsonFormatter().format(record))
    assert payload["message"] == "request"
    assert payload["status"] == 200
    assert payload["path"] == "/health"
    assert "timestamp" in payload


# --- warehouse & orders --------------------------------------------------------


def test_warehouse_layout(client: TestClient) -> None:
    body = client.get("/warehouse").json()
    assert body["aisle_count"] == len(body["aisle_x_m"]) == 10
    assert body["depot"]["label"] == "Zone d'expédition"


def test_sample_orders(client: TestClient) -> None:
    orders = client.get("/orders/sample", params={"count": 5, "seed": 1}).json()
    assert [o["id"] for o in orders] == [f"CMD-00000{i}" for i in range(1, 6)]
    assert all(o["n_lines"] == len(o["lines"]) for o in orders)
    assert client.get("/orders/sample", params={"count": 0}).status_code == 422


# --- routing --------------------------------------------------------------------


def test_optimize_simulated_order(client: TestClient) -> None:
    r = client.post("/optimize-route", json={"order_id": "CMD-000001", "time_limit_ms": 50})
    assert r.status_code == 200
    body = r.json()
    routes = body["routes"]
    assert set(routes) == {"naive", "sshape", "ortools"}
    assert routes["naive"]["gain_vs_naive_pct"] == 0
    assert routes["ortools"]["distance_m"] <= routes["sshape"]["distance_m"]
    assert routes["ortools"]["gain_vs_naive_pct"] > 0
    assert body["best_method"] == "ortools"
    depot = client.get("/warehouse").json()["depot"]
    path = routes["ortools"]["path"]
    assert path[0] == path[-1] == {"x_m": depot["x_m"], "y_m": depot["y_m"]}
    assert sorted(routes["ortools"]["sequence"]) == list(range(len(body["picks"])))


def test_same_order_as_sample_endpoint(client: TestClient) -> None:
    sample = client.get("/orders/sample", params={"count": 3}).json()[2]
    body = client.post(
        "/optimize-route", json={"order_id": sample["id"], "methods": ["naive"]}
    ).json()
    assert [p["location_id"] for p in body["picks"]] == [
        li["location_id"] for li in sample["lines"]
    ]


def test_optimize_explicit_locations_deduplicated(client: TestClient) -> None:
    ids = ["A01-L-03-1", "A05-R-12-2", "A01-L-03-1", "A09-L-18-4"]
    r = client.post("/optimize-route", json={"location_ids": ids, "methods": ["sshape", "ortools"]})
    assert r.status_code == 200
    body = r.json()
    assert len(body["picks"]) == 3
    assert body["routes"]["ortools"]["gain_vs_naive_pct"] is None  # naive not requested


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({}, 422),  # neither order_id nor location_ids
        ({"order_id": "CMD-000001", "location_ids": ["A01-L-01-1"]}, 422),  # both
        ({"order_id": "BAD-1"}, 422),
        ({"order_id": "CMD-1"}, 422),  # canonical ids only (as returned by /orders/sample)
        ({"order_id": "CMD-000001", "seed": 10_001}, 422),
        ({"location_ids": ["A01-L-01-1"] * 501}, 422),
        ({"order_id": "CMD-002001"}, 404),
        ({"order_id": "CMD-000000"}, 404),
        ({"location_ids": ["Z99-L-01-1"]}, 422),
        ({"location_ids": []}, 422),
        ({"order_id": "CMD-000001", "methods": []}, 422),
        ({"order_id": "CMD-000001", "methods": ["dijkstra"]}, 422),
        ({"order_id": "CMD-000001", "time_limit_ms": 0}, 422),
        ({"location_ids": [f"A01-L-{b:02d}-{lv}" for b in range(1, 21) for lv in (1, 2, 3)]}, 422),
    ],
)
def test_optimize_route_errors(client: TestClient, payload: dict[str, object], status: int) -> None:
    assert client.post("/optimize-route", json=payload).status_code == status


# --- resource limits (OWASP A06 / A10: unbounded CPU consumption) -------------------


def test_heavy_endpoints_are_rejected_when_all_compute_slots_are_busy(tmp_path: Path) -> None:
    """A public client must not be able to queue unlimited CPU-bound solves (OR-Tools, LightGBM):
    once every slot is taken, heavy endpoints answer 503 at once, and /health stays available."""
    settings = Settings(log_format="text", results_dir=tmp_path, max_concurrent_computations=1)
    route = {"order_id": "CMD-000001", "methods": ["naive"]}
    forecast = {"horizon_days": 7, "model": "naive_last_week"}
    with TestClient(create_app(settings)) as c:
        slots = c.app.state.compute_slots  # type: ignore[attr-defined]
        assert slots.acquire(blocking=False)  # another request is computing
        try:
            for path, payload in (("/optimize-route", route), ("/forecast", forecast)):
                busy = c.post(path, json=payload)
                assert busy.status_code == 503
                assert busy.headers["Retry-After"] == "5"
                assert "occupé" in busy.json()["detail"]
            assert c.get("/health").status_code == 200
        finally:
            slots.release()
        # Slots are released after each request, including failed ones.
        assert c.post("/optimize-route", json={"order_id": "CMD-000000"}).status_code == 404
        assert c.post("/optimize-route", json=route).status_code == 200
        assert c.post("/forecast", json=forecast).status_code == 200


def test_max_concurrent_computations_is_positive() -> None:
    with pytest.raises(ValueError, match="max_concurrent_computations"):
        Settings(max_concurrent_computations=0)


# --- forecast ---------------------------------------------------------------------


def test_forecast_options(client: TestClient) -> None:
    body = client.get("/forecast/options").json()
    assert body["source"] == "online_retail"
    assert body["series"] == ["international", "united_kingdom"]
    assert "lightgbm" in body["models"]
    assert body["default_staffing"]["lines_per_hour"] > 0
    synthetic = client.get("/forecast/options", params={"source": "synthetic"}).json()
    assert "electronics" in synthetic["series"]


def test_forecast_with_staffing(client: TestClient) -> None:
    payload = {
        "series_id": "united_kingdom",
        "horizon_days": 7,
        "model": "seasonal_mean",
        "staffing": {"lines_per_hour": 100, "hours_per_shift": 7, "safety_margin": 0},
    }
    r = client.post("/forecast", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["source"] == "online_retail"
    assert len(body["forecast"]) == 7
    for point in body["forecast"]:
        expected = 0 if not point["is_open"] else max(1, -(-point["value"] // 700))
        assert point["pickers"] == expected
    assert body["backtest"]["mae"] >= 0


@pytest.mark.parametrize(
    ("payload", "status"),
    [
        ({"series_id": "unknown"}, 404),
        ({"horizon_days": 0}, 422),
        ({"horizon_days": 61}, 422),
        ({"model": "prophet"}, 422),
        ({"staffing": {"lines_per_hour": -5}}, 422),
        ({"staffing": {"lines_per_hour": 1e-310}}, 422),
    ],
)
def test_forecast_errors(client: TestClient, payload: dict[str, object], status: int) -> None:
    assert client.post("/forecast", json=payload).status_code == status


def test_internal_error_is_a_generic_500(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_: object, **__: object) -> None:
        raise ValueError("secret internal detail")

    monkeypatch.setattr(forecast_service, "run_forecast", boom)
    with TestClient(create_app(settings), raise_server_exceptions=False) as c:
        r = c.post("/forecast", json={}, headers={"X-Request-ID": "req-1"})
    assert r.status_code == 500
    assert r.json() == {"detail": "erreur interne", "request_id": "req-1"}
    assert r.headers["X-Request-ID"] == "req-1"


def test_m5_not_downloaded_gives_503(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    def missing(*_: object, **__: object) -> None:
        raise FileNotFoundError("Données M5 absentes")

    monkeypatch.setattr(forecast_service, "run_forecast", missing)
    monkeypatch.setattr(forecast_service, "list_series", missing)
    r = client.post("/forecast", json={"source": "m5"})
    assert r.status_code == 503
    assert "/" not in r.json()["detail"], "no server path in error messages"
    assert client.get("/forecast/options", params={"source": "m5"}).status_code == 503


def test_forecast_horizon_is_truncated_from_a_tier(client: TestClient) -> None:
    body = client.post("/forecast", json={"horizon_days": 10, "model": "naive_last_week"}).json()
    assert body["horizon_days"] == 10
    assert len(body["forecast"]) == 10


def test_training_horizon_tiers() -> None:
    assert [training_horizon(h) for h in (1, 7, 8, 14, 29, 60)] == [7, 7, 14, 14, 42, 60]


# --- benchmarks ----------------------------------------------------------------------


def test_benchmarks_missing_then_present(client: TestClient, settings: Settings) -> None:
    assert client.get("/benchmarks").status_code == 404
    (settings.results_dir / "benchmark.json").write_text('{"orders": 3}', encoding="utf-8")
    (settings.results_dir / "forecast_metrics.json").write_text("{broken", encoding="utf-8")
    body = client.get("/benchmarks").json()
    assert body == {"routing": {"orders": 3}, "forecast": None}
    (settings.results_dir / "forecast_metrics.json").write_text("[1, 2]", encoding="utf-8")
    assert client.get("/benchmarks").json()["forecast"] is None


def test_benchmarks_from_repository_results() -> None:
    with TestClient(create_app(Settings(log_format="text"))) as c:
        body = c.get("/benchmarks").json()
    assert body["routing"]["orders"] == 1000
    # results/forecast_metrics.json comes from `make forecast-eval` on the real default data.
    assert body["forecast"]["source"] == "online_retail"
    assert body["forecast"]["best_model"] == "seasonal_mean"
