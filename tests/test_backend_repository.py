"""Tests unitaires pour backend/config.py et backend/repository.py."""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import MagicMock

from backend.config import BackendConfig
from backend.repository import DatabaseMobilityRepository, compute_distribution_buckets


def test_backend_config_from_env(monkeypatch):
    monkeypatch.setenv("POSTGRES_HOST", "pg-prod")
    monkeypatch.setenv("BACKEND_PORT", "tcp://10.43.224.247:8000")
    monkeypatch.setenv("POSTGRES_PORT", "invalid")
    monkeypatch.setenv("CASSANDRA_HOSTS", "c0,c1,c2")
    monkeypatch.setenv("CASSANDRA_ENABLED", "false")
    monkeypatch.setenv("CORS_ORIGINS", "http://localhost:8501,http://127.0.0.1:8501")

    cfg = BackendConfig.from_env()
    assert cfg.postgres_host == "pg-prod"
    assert cfg.port == 8000
    assert cfg.postgres_port == 5432
    assert cfg.cassandra_hosts == ("c0", "c1", "c2")
    assert cfg.cassandra_enabled is False
    assert len(cfg.cors_origins) == 2


def test_compute_distribution_buckets():
    buckets = compute_distribution_buckets([("critical", 1), ("ok", 3)], total=4)
    assert buckets[0] == {"label": "critical", "count": 1, "percentage": 25.0}
    assert buckets[1] == {"label": "ok", "count": 3, "percentage": 75.0}

    empty = compute_distribution_buckets([("critical", 0)], total=0)
    assert empty[0]["percentage"] == 0.0


def _make_fake_pg_conn(fetchone_values=None, fetchall_values=None):
    cur = MagicMock()
    if fetchone_values is not None:
        cur.fetchone.side_effect = list(fetchone_values)
    if fetchall_values is not None:
        cur.fetchall.side_effect = list(fetchall_values)
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn, cur


def test_repository_postgres_methods(monkeypatch):
    repo = DatabaseMobilityRepository(BackendConfig(cassandra_enabled=False))

    # check_postgres OK / KO
    conn_ok, _ = _make_fake_pg_conn(fetchone_values=[(1,)])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_ok)
    assert repo.check_postgres() is True

    monkeypatch.setattr(repo, "_pg_connect", lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert repo.check_postgres() is False
    assert repo.check_cassandra() is False

    # get_latest_ingestion, get_latest_weather, get_kpis, get_vehicle_by_id
    ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    conn, _ = _make_fake_pg_conn(fetchone_values=[{"run_id": "1", "snapshot_ts": ts, "status": "success"}])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn)
    assert repo.get_latest_ingestion()["status"] == "success"

    conn_w, _ = _make_fake_pg_conn(fetchone_values=[{"temperature_c": 9.5}])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_w)
    assert repo.get_latest_weather()["temperature_c"] == 9.5

    conn_k, _ = _make_fake_pg_conn(fetchone_values=[{"total_vehicles": 10}])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_k)
    assert repo.get_kpis()["total_vehicles"] == 10

    conn_v1, _ = _make_fake_pg_conn(fetchone_values=[{"bike_id": "b1"}])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_v1)
    assert repo.get_vehicle_by_id("b1")["bike_id"] == "b1"

    conn_types, _ = _make_fake_pg_conn(fetchall_values=[[("dott_bicycle",), ("dott_scooter",)]])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_types)
    assert repo.get_vehicle_types() == ["dott_bicycle", "dott_scooter"]


def test_repository_get_vehicles_and_distributions(monkeypatch):
    repo = DatabaseMobilityRepository(BackendConfig(cassandra_enabled=False))

    conn_v, cur_v = _make_fake_pg_conn(
        fetchone_values=[{"total": 1}],
        fetchall_values=[[{"bike_id": "b1", "battery_percent": 15.0}]],
    )
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_v)
    rows, total = repo.get_vehicles(
        min_battery=5.0,
        max_battery=20.0,
        battery_category="critical",
        min_range_km=1.0,
        max_range_km=30.0,
        available_only=True,
        is_disabled=False,
        is_reserved=False,
        vehicle_type="dott_bicycle",
        limit=10,
        offset=0,
    )
    assert total == 1
    assert rows[0]["bike_id"] == "b1"
    assert cur_v.execute.call_count == 2

    # Distributions
    conn_d, _ = _make_fake_pg_conn(
        fetchone_values=[(10,), (7, 2, 1)],
        fetchall_values=[
            [("critical", 2), ("low", 3), ("ok", 5)],
            [("0-20%", 2), ("20-40%", 3), ("60-80%", 5)],
            [("0-10 km", 2), ("25-45 km", 8)],
            [("dott_bicycle", 10)],
        ],
    )
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_d)
    dist = repo.get_distributions()
    assert dist["battery_categories"][0]["count"] == 2
    assert dist["status_breakdown"][0]["count"] == 7


def test_repository_history_cassandra_and_postgres_fallback(monkeypatch):
    repo = DatabaseMobilityRepository(BackendConfig(cassandra_enabled=True))
    ts = datetime(2026, 12, 4, 10, 0)

    fake_row = SimpleNamespace(
        snapshot_ts=ts,
        total_vehicles=100,
        available_vehicles=80,
        disabled_vehicles=10,
        reserved_vehicles=10,
        critical_battery_vehicles=12,
        low_battery_vehicles=20,
        ok_battery_vehicles=68,
        avg_battery_percent=58.0,
        avg_range_km=35.0,
        temperature_c=9.0,
        humidity_percent=75.0,
        precipitation_mm=0.0,
        wind_speed_kmh=10.0,
    )
    fake_session = MagicMock()
    fake_session.execute.return_value = [fake_row]
    monkeypatch.setattr(repo, "_get_cassandra_session", lambda: fake_session)

    assert repo.check_cassandra() is True
    source, points = repo.get_history(hours=6, limit=50)
    assert source == "cassandra"
    assert len(points) >= 1
    assert points[0]["total_vehicles"] == 100

    # Fallback PostgreSQL si Cassandra lève une exception
    monkeypatch.setattr(
        repo,
        "_get_cassandra_session",
        lambda: (_ for _ in ()).throw(RuntimeError("cassandra unreachable")),
    )
    conn_pg, _ = _make_fake_pg_conn(fetchall_values=[[{"snapshot_ts": ts, "total_vehicles": 50}]])
    monkeypatch.setattr(repo, "_pg_connect", lambda: conn_pg)

    source_fb, points_fb = repo.get_history(hours=6, limit=50)
    assert source_fb == "postgres"
    assert points_fb[0]["total_vehicles"] == 50

    repo._cassandra_cluster = MagicMock()
    repo.close()
    assert repo._cassandra_cluster is None
