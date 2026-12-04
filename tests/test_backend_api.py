"""Tests d'intégration de l'API REST FastAPI et de l'exposition Prometheus."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.config import BackendConfig
from backend.main import create_app


class FakeMobilityRepository:
    """Dépôt en mémoire simulant PostgreSQL et Cassandra pour tester tous les endpoints."""

    def __init__(self) -> None:
        self.pg_up = True
        self.cass_up = True
        self.raise_on_query = False
        self.ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
        self.weather: dict[str, Any] | None = {
            "snapshot_ts": self.ts,
            "observed_at": self.ts,
            "latitude": 48.8566,
            "longitude": 2.3522,
            "temperature_c": 8.5,
            "humidity_percent": 80.0,
            "precipitation_mm": 0.0,
            "wind_speed_kmh": 11.2,
        }
        self.vehicles: list[dict[str, Any]] = [
            {
                "bike_id": "bike-crit-1",
                "vehicle_type_id": "dott_bicycle",
                "lat": 48.8566,
                "lon": 2.3522,
                "battery_percent": 12.0,
                "battery_category": "critical",
                "range_km": 9.5,
                "is_disabled": False,
                "is_reserved": False,
                "is_available": True,
                "last_reported": self.ts,
                "snapshot_ts": self.ts,
            },
            {
                "bike_id": "bike-ok-2",
                "vehicle_type_id": "dott_scooter",
                "lat": 48.8641,
                "lon": 2.3785,
                "battery_percent": 78.0,
                "battery_category": "ok",
                "range_km": 48.0,
                "is_disabled": False,
                "is_reserved": True,
                "is_available": False,
                "last_reported": self.ts,
                "snapshot_ts": self.ts,
            },
        ]

    def _guard(self) -> None:
        if self.raise_on_query:
            raise RuntimeError("DB failure simulated")

    def check_postgres(self) -> bool:
        return self.pg_up

    def check_cassandra(self) -> bool:
        return self.cass_up

    def get_latest_ingestion(self) -> dict[str, Any] | None:
        self._guard()
        return {"run_id": "run-1", "snapshot_ts": self.ts, "status": "success"}

    def get_latest_weather(self) -> dict[str, Any] | None:
        self._guard()
        return self.weather

    def get_kpis(self) -> dict[str, Any]:
        self._guard()
        return {
            "total_vehicles": 2,
            "available_vehicles": 1,
            "disabled_vehicles": 0,
            "reserved_vehicles": 1,
            "critical_battery_vehicles": 1,
            "low_battery_vehicles": 0,
            "ok_battery_vehicles": 1,
            "unknown_battery_vehicles": 0,
            "avg_battery_percent": 45.0,
            "avg_range_km": 28.75,
        }

    def get_vehicles(self, **filters) -> tuple[list[dict[str, Any]], int]:
        self._guard()
        items = list(self.vehicles)
        if filters.get("battery_category"):
            items = [v for v in items if v["battery_category"] == filters["battery_category"]]
        if filters.get("min_battery") is not None:
            items = [v for v in items if v["battery_percent"] >= filters["min_battery"]]
        if filters.get("max_battery") is not None:
            items = [v for v in items if v["battery_percent"] <= filters["max_battery"]]
        if filters.get("available_only") is True:
            items = [v for v in items if v["is_available"]]
        if filters.get("vehicle_type"):
            items = [v for v in items if v["vehicle_type_id"] == filters["vehicle_type"]]
        total = len(items)
        offset = filters.get("offset", 0)
        limit = filters.get("limit", 1000)
        return items[offset : offset + limit], total

    def get_vehicle_by_id(self, bike_id: str) -> dict[str, Any] | None:
        self._guard()
        for v in self.vehicles:
            if v["bike_id"] == bike_id:
                return v
        return None

    def get_vehicle_types(self) -> list[str]:
        self._guard()
        return ["dott_bicycle", "dott_scooter"]

    def get_distributions(self) -> dict[str, list[dict[str, Any]]]:
        self._guard()
        return {
            "battery_categories": [{"label": "critical", "count": 1, "percentage": 50.0}],
            "battery_histogram": [{"label": "0-20%", "count": 1, "percentage": 50.0}],
            "range_histogram": [{"label": "0-10 km", "count": 1, "percentage": 50.0}],
            "status_breakdown": [{"label": "Disponible", "count": 1, "percentage": 50.0}],
            "vehicle_types": [{"label": "dott_bicycle", "count": 1, "percentage": 50.0}],
        }

    def get_history(self, *, hours: int = 24, limit: int = 200) -> tuple[str, list[dict[str, Any]]]:
        self._guard()
        source = "cassandra" if self.cass_up else "postgres"
        return source, [
            {
                "snapshot_ts": self.ts,
                "total_vehicles": 2,
                "available_vehicles": 1,
                "disabled_vehicles": 0,
                "reserved_vehicles": 1,
                "critical_battery_vehicles": 1,
                "low_battery_vehicles": 0,
                "ok_battery_vehicles": 1,
                "avg_battery_percent": 45.0,
                "avg_range_km": 28.75,
                "temperature_c": 8.5,
                "humidity_percent": 80.0,
                "precipitation_mm": 0.0,
                "wind_speed_kmh": 11.2,
            }
        ]


@pytest.fixture
def api_context():
    repo = FakeMobilityRepository()
    app = create_app(config=BackendConfig(city="paris"), repository=repo)
    with TestClient(app) as client:
        yield client, repo


def test_root_and_liveness(api_context):
    client, _ = api_context
    r_root = client.get("/")
    assert r_root.status_code == 200
    assert r_root.json()["city"] == "paris"

    r_live = client.get("/api/live")
    assert r_live.status_code == 200
    assert r_live.json() == {"status": "alive"}


def test_health_states(api_context):
    client, repo = api_context

    # Healthy
    r_ok = client.get("/api/health")
    assert r_ok.status_code == 200
    assert r_ok.json()["status"] == "healthy"

    # Degraded (Cassandra down, Postgres up)
    repo.cass_up = False
    r_deg = client.get("/api/health")
    assert r_deg.status_code == 200
    assert r_deg.json()["status"] == "degraded"
    assert r_deg.json()["cassandra"] == "down"

    # Unhealthy (Postgres down)
    repo.pg_up = False
    r_ko = client.get("/api/health")
    assert r_ko.status_code == 503
    assert r_ko.json()["status"] == "unhealthy"


def test_kpis_and_metrics(api_context):
    client, _ = api_context
    r = client.get("/api/kpis")
    assert r.status_code == 200
    body = r.json()
    assert body["total_vehicles"] == 2
    assert body["critical_battery_vehicles"] == 1
    assert body["weather"]["temperature_c"] == 8.5

    r_metrics = client.get("/metrics")
    assert r_metrics.status_code == 200
    assert "mobility_http_requests_total" in r_metrics.text
    assert "mobility_fleet_critical_battery_vehicles" in r_metrics.text


def test_vehicles_filtering_and_critical_endpoint(api_context):
    client, _ = api_context

    r_all = client.get("/api/vehicles")
    assert r_all.status_code == 200
    assert r_all.json()["total_matching"] == 2

    r_crit = client.get("/api/vehicles/critical")
    assert r_crit.status_code == 200
    assert r_crit.json()["count"] == 1
    assert r_crit.json()["vehicles"][0]["bike_id"] == "bike-crit-1"

    r_filtered = client.get("/api/vehicles?min_battery=50&vehicle_type=dott_scooter")
    assert r_filtered.status_code == 200
    assert r_filtered.json()["count"] == 1

    # Validation d'incohérence de bornes -> 400
    assert client.get("/api/vehicles?min_battery=80&max_battery=20").status_code == 400
    assert client.get("/api/vehicles?min_range_km=50&max_range_km=10").status_code == 400


def test_vehicle_detail_types_weather_distributions_history(api_context):
    client, repo = api_context

    assert client.get("/api/vehicles/bike-crit-1").status_code == 200
    assert client.get("/api/vehicles/unknown-bike").status_code == 404

    assert client.get("/api/vehicle-types").json()["vehicle_types"] == ["dott_bicycle", "dott_scooter"]

    assert client.get("/api/weather/current").status_code == 200
    repo.weather = None
    assert client.get("/api/weather/current").status_code == 404

    r_dist = client.get("/api/stats/distributions")
    assert r_dist.status_code == 200
    assert len(r_dist.json()["battery_categories"]) == 1

    r_hist = client.get("/api/history?hours=24")
    assert r_hist.status_code == 200
    assert r_hist.json()["source"] == "cassandra"
    assert r_hist.json()["count"] == 1


def test_endpoints_return_503_on_database_error(api_context):
    client, repo = api_context
    repo.raise_on_query = True

    for path in (
        "/api/kpis",
        "/api/vehicles",
        "/api/vehicles/bike-crit-1",
        "/api/vehicle-types",
        "/api/weather/current",
        "/api/stats/distributions",
        "/api/history",
    ):
        assert client.get(path).status_code == 503
