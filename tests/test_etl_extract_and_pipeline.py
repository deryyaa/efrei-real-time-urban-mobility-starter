"""Tests unitaires pour config, extract, load et l'orchestrateur du pipeline ETL."""
from __future__ import annotations

from datetime import datetime, timezone
from unittest.mock import MagicMock
from uuid import uuid4

import pandas as pd
import pytest

from data_pipeline import extract, pipeline
from data_pipeline.config import PipelineConfig
from data_pipeline.load import CassandraLoader, PostgresLoader, _to_native_or_none
from starter.api.dott_api import GBFSError
from starter.api.weather_api import WeatherAPIError


def test_pipeline_config_from_env(monkeypatch):
    monkeypatch.setenv("MOBILITY_CITY", "Paris")
    monkeypatch.setenv("CASSANDRA_HOSTS", "cass-0, cass-1, cass-2")
    monkeypatch.setenv("CASSANDRA_ENABLED", "true")
    monkeypatch.setenv("CASSANDRA_CONSISTENCY", "quorum")
    monkeypatch.setenv("POSTGRES_HOST", "pg-service")
    monkeypatch.setenv("ETL_INTERVAL_SECONDS", "120")

    cfg = PipelineConfig.from_env()
    assert cfg.city == "paris"
    assert cfg.cassandra_hosts == ("cass-0", "cass-1", "cass-2")
    assert cfg.cassandra_enabled is True
    assert cfg.cassandra_consistency == "QUORUM"
    assert cfg.postgres_host == "pg-service"
    assert cfg.interval_seconds == 120


def test_extract_vehicles_retry_then_success(monkeypatch):
    attempts = {"count": 0}

    def flaky_get_vehicles():
        attempts["count"] += 1
        if attempts["count"] < 2:
            raise GBFSError("temporary failure")
        return [{"bike_id": "b1", "lat": 48.85, "lon": 2.35}]

    monkeypatch.setattr(extract, "get_vehicles", flaky_get_vehicles)
    result = extract.extract_vehicles(max_retries=3, retry_delay=0.0)
    assert len(result) == 1
    assert attempts["count"] == 2


def test_extract_weather_fails_after_retries(monkeypatch):
    monkeypatch.setattr(
        extract,
        "get_current_weather",
        lambda **kwargs: (_ for _ in ()).throw(WeatherAPIError("down")),
    )
    with pytest.raises(extract.ExtractionError):
        extract.extract_weather(max_retries=2, retry_delay=0.0)


def test_to_native_or_none():
    assert _to_native_or_none(None) is None
    assert _to_native_or_none(float("nan")) is None
    ts = pd.Timestamp("2026-12-04T10:00:00Z")
    assert isinstance(_to_native_or_none(ts), datetime)
    assert _to_native_or_none(42.5) == 42.5


def test_postgres_loader_executes_transaction(monkeypatch):
    cfg = PipelineConfig()
    loader = PostgresLoader(cfg)

    fake_cursor = MagicMock()
    fake_conn = MagicMock()
    fake_conn.__enter__.return_value = fake_conn
    fake_conn.cursor.return_value.__enter__.return_value = fake_cursor

    monkeypatch.setattr(loader, "_connect", lambda: fake_conn)
    executed_batches = []
    monkeypatch.setattr(
        "psycopg2.extras.execute_values",
        lambda cur, sql, rows, **kwargs: executed_batches.append((sql, rows)),
    )

    ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    df = pd.DataFrame(
        [
            {
                "bike_id": "bike-1",
                "vehicle_type_id": "dott_bicycle",
                "lat": 48.8566,
                "lon": 2.3522,
                "battery_percent": 18.0,
                "battery_category": "critical",
                "range_km": 14.5,
                "is_disabled": False,
                "is_reserved": False,
                "is_available": True,
                "last_reported": ts,
                "snapshot_ts": ts,
            }
        ]
    )
    kpis = {
        "total_vehicles": 1,
        "available_vehicles": 1,
        "disabled_vehicles": 0,
        "reserved_vehicles": 0,
        "critical_battery_vehicles": 1,
        "low_battery_vehicles": 0,
        "ok_battery_vehicles": 0,
        "unknown_battery_vehicles": 0,
        "avg_battery_percent": 18.0,
        "avg_range_km": 14.5,
    }
    weather = {
        "observed_at": ts,
        "latitude": 48.8566,
        "longitude": 2.3522,
        "temperature_c": 9.0,
        "humidity_percent": 75.0,
        "precipitation_mm": 0.0,
        "wind_speed_kmh": 8.0,
    }

    loader.load_snapshot(
        run_id=uuid4(),
        snapshot_ts=ts,
        vehicles_df=df,
        kpis=kpis,
        weather=weather,
        fetched_count=1,
        valid_count=1,
        rejected_count=0,
        status="success",
        duration_ms=120,
    )

    assert len(executed_batches) == 2
    assert fake_cursor.execute.call_count >= 3
    fake_conn.close.assert_called_once()


def test_cassandra_loader_writes_kpis_and_vehicles(monkeypatch):
    cfg = PipelineConfig(cassandra_consistency="QUORUM")
    loader = CassandraLoader(cfg)

    fake_cluster = MagicMock()
    fake_session = MagicMock()
    monkeypatch.setattr(loader, "_connect", lambda: (fake_cluster, fake_session))

    concurrent_calls = []
    monkeypatch.setattr(
        "cassandra.concurrent.execute_concurrent_with_args",
        lambda session, stmt, params, concurrency=50: concurrent_calls.append(len(params)),
    )

    ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    df = pd.DataFrame(
        [
            {
                "bike_id": "bike-1",
                "vehicle_type_id": "dott_bicycle",
                "lat": 48.8566,
                "lon": 2.3522,
                "battery_percent": 65.0,
                "battery_category": "ok",
                "range_km": 40.0,
                "is_disabled": False,
                "is_reserved": False,
                "is_available": True,
                "last_reported": ts,
                "snapshot_ts": ts,
            }
        ]
    )
    kpis = {
        "total_vehicles": 1,
        "available_vehicles": 1,
        "disabled_vehicles": 0,
        "reserved_vehicles": 0,
        "critical_battery_vehicles": 0,
        "low_battery_vehicles": 0,
        "ok_battery_vehicles": 1,
        "unknown_battery_vehicles": 0,
        "avg_battery_percent": 65.0,
        "avg_range_km": 40.0,
    }

    written = loader.load_snapshot(
        run_id=uuid4(),
        snapshot_ts=ts,
        vehicles_df=df,
        kpis=kpis,
        weather={"temperature_c": 10.0, "humidity_percent": 70.0, "precipitation_mm": 0.0, "wind_speed_kmh": 11.0},
    )

    assert written == 1
    assert concurrent_calls == [1, 1]
    fake_cluster.shutdown.assert_called_once()


def test_run_once_success_and_dry_run(monkeypatch):
    sample_vehicles = [
        {
            "bike_id": "bike-10",
            "vehicle_type_id": "dott_bicycle",
            "lat": 48.8566,
            "lon": 2.3522,
            "current_fuel_percent": 0.15,
            "current_range_meters": 10000,
            "is_disabled": False,
            "is_reserved": False,
            "last_reported": 1700000000,
        }
    ]
    sample_weather = {
        "latitude": 48.8566,
        "longitude": 2.3522,
        "current": {
            "time": "2026-12-04T10:00",
            "temperature_2m": 8.0,
            "relative_humidity_2m": 80,
            "precipitation": 0.0,
            "wind_speed_10m": 10.0,
        },
    }
    monkeypatch.setattr(pipeline, "extract_vehicles", lambda **kw: sample_vehicles)
    monkeypatch.setattr(pipeline, "extract_weather", lambda **kw: sample_weather)

    # 1. Dry-run
    dry_res = pipeline.run_once(PipelineConfig(), dry_run=True)
    assert dry_res.status == "success"
    assert dry_res.valid_count == 1
    assert dry_res.kpis["critical_battery_vehicles"] == 1

    # 2. Full run with mocked loaders
    pg_mock = MagicMock()
    cass_mock = MagicMock()
    res = pipeline.run_once(
        PipelineConfig(cassandra_enabled=True),
        dry_run=False,
        postgres_loader=pg_mock,
        cassandra_loader=cass_mock,
    )
    assert res.status == "success"
    assert res.postgres_ok is True
    assert res.cassandra_ok is True
    pg_mock.load_snapshot.assert_called_once()
    cass_mock.load_snapshot.assert_called_once()


def test_run_once_partial_when_weather_fails(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "extract_vehicles",
        lambda **kw: [{"bike_id": "b1", "lat": 48.85, "lon": 2.35, "current_fuel_percent": 0.5}],
    )
    monkeypatch.setattr(
        pipeline,
        "extract_weather",
        lambda **kw: (_ for _ in ()).throw(extract.ExtractionError("weather down")),
    )

    pg_mock = MagicMock()
    res = pipeline.run_once(
        PipelineConfig(cassandra_enabled=False),
        postgres_loader=pg_mock,
    )
    assert res.status == "partial"
    assert res.weather_ok is False
    assert res.postgres_ok is True


def test_run_once_failed_when_dott_and_postgres_fail(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "extract_vehicles",
        lambda **kw: (_ for _ in ()).throw(extract.ExtractionError("dott down")),
    )
    monkeypatch.setattr(
        pipeline,
        "extract_weather",
        lambda **kw: (_ for _ in ()).throw(extract.ExtractionError("weather down")),
    )
    pg_mock = MagicMock()
    pg_mock.load_snapshot.side_effect = RuntimeError("pg down")

    res = pipeline.run_once(
        PipelineConfig(cassandra_enabled=False),
        postgres_loader=pg_mock,
    )
    assert res.status == "failed"
    assert res.postgres_ok is False
    assert "PostgreSQL" in (res.error_message or "")


def test_pipeline_cli_once_dry_run(monkeypatch):
    monkeypatch.setattr(
        pipeline,
        "extract_vehicles",
        lambda **kw: [{"bike_id": "b1", "lat": 48.8566, "lon": 2.3522, "current_fuel_percent": 0.6}],
    )
    monkeypatch.setattr(
        pipeline,
        "extract_weather",
        lambda **kw: {"latitude": 48.8566, "longitude": 2.3522, "current": {"temperature_2m": 9.0}},
    )
    exit_code = pipeline.main(["--once", "--dry-run"])
    assert exit_code == 0
