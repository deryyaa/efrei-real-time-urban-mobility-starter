"""Tests unitaires de l'étape Transform du pipeline ETL."""
from __future__ import annotations

from datetime import datetime, timezone

import pandas as pd
import pytest

from data_pipeline.transform import (
    classify_battery,
    compute_fleet_kpis,
    compute_is_available,
    normalize_battery_percent,
    normalize_range_km,
    parse_bool_flag,
    parse_timestamp,
    transform_vehicles,
    transform_weather,
)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (0.0, 0.0),
        (0.18, 18.0),
        (0.755, 75.5),
        (1.0, 100.0),
        (55.0, 55.0),
        (100, 100.0),
        ("0.42", 42.0),
        (-0.1, None),
        (105.0, None),
        (None, None),
        (True, None),
        ("invalid", None),
        (float("nan"), None),
    ],
)
def test_normalize_battery_percent(raw, expected):
    assert normalize_battery_percent(raw) == expected


@pytest.mark.parametrize(
    ("percent", "expected"),
    [
        (0.0, "critical"),
        (19.99, "critical"),
        (20.0, "low"),
        (39.9, "low"),
        (40.0, "ok"),
        (100.0, "ok"),
        (None, "unknown"),
        (float("nan"), "unknown"),
    ],
)
def test_classify_battery(percent, expected):
    assert classify_battery(percent) == expected


@pytest.mark.parametrize(
    ("meters", "expected"),
    [
        (0, 0.0),
        (14500, 14.5),
        ("58250", 58.25),
        (-10, None),
        (None, None),
        (False, None),
        ("bad", None),
        (float("nan"), None),
    ],
)
def test_normalize_range_km(meters, expected):
    assert normalize_range_km(meters) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        (True, True),
        (False, False),
        (1, True),
        (0, False),
        ("true", True),
        ("YES", True),
        ("0", False),
        ("no", False),
        (None, False),
        (float("nan"), False),
        ("unexpected", False),
    ],
)
def test_parse_bool_flag(raw, expected):
    assert parse_bool_flag(raw, default=False) is expected


def test_parse_timestamp_variants():
    ts_unix = parse_timestamp(1700000000)
    assert ts_unix == datetime.fromtimestamp(1700000000, tz=timezone.utc)

    ts_iso = parse_timestamp("2026-12-01T13:00:00Z")
    assert ts_iso == datetime(2026, 12, 1, 13, 0, 0, tzinfo=timezone.utc)

    ts_naive_iso = parse_timestamp("2026-12-01T13:00:00")
    assert ts_naive_iso.tzinfo == timezone.utc

    naive_dt = datetime(2026, 12, 1, 12, 0)
    assert parse_timestamp(naive_dt).tzinfo == timezone.utc

    aware_dt = datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc)
    assert parse_timestamp(aware_dt) == aware_dt

    assert parse_timestamp(None) is None
    assert parse_timestamp(True) is None
    assert parse_timestamp(-5) is None
    assert parse_timestamp("") is None
    assert parse_timestamp("not-a-date") is None
    assert parse_timestamp([]) is None


def test_compute_is_available():
    assert compute_is_available(False, False) is True
    assert compute_is_available(True, False) is False
    assert compute_is_available(False, True) is False
    assert compute_is_available(True, True) is False


def test_transform_vehicles_cleans_deduplicates_and_computes_kpis():
    snapshot_ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    raw = [
        # Valide critique (< 20%)
        {
            "bike_id": "bike-1",
            "vehicle_type_id": "dott_bicycle",
            "lat": 48.8566,
            "lon": 2.3522,
            "current_fuel_percent": 0.15,
            "current_range_meters": 12000,
            "is_disabled": False,
            "is_reserved": False,
            "last_reported": 1700000100,
        },
        # Doublon plus ancien pour bike-1 (doit être éliminé)
        {
            "bike_id": "bike-1",
            "vehicle_type_id": "dott_bicycle",
            "lat": 48.8566,
            "lon": 2.3522,
            "current_fuel_percent": 0.90,
            "current_range_meters": 50000,
            "is_disabled": False,
            "is_reserved": False,
            "last_reported": 1700000000,
        },
        # Valide correct, réservé
        {
            "bike_id": "bike-2",
            "vehicle_type_id": "",
            "lat": 48.864,
            "lon": 2.378,
            "current_fuel_percent": 0.80,
            "current_range_meters": 60000,
            "is_disabled": False,
            "is_reserved": True,
            "last_reported": 1700000200,
        },
        # Valide faible, désactivé
        {
            "bike_id": "bike-3",
            "vehicle_type_id": "dott_scooter",
            "lat": 48.870,
            "lon": 2.330,
            "current_fuel_percent": 0.30,
            "current_range_meters": 22000,
            "is_disabled": True,
            "is_reserved": False,
        },
        # Rejeté : hors Paris (0, 0)
        {
            "bike_id": "bike-out",
            "lat": 0.0,
            "lon": 0.0,
            "current_fuel_percent": 0.5,
        },
        # Rejeté : bike_id vide
        {"bike_id": "   ", "lat": 48.85, "lon": 2.35},
        # Rejeté : coordonnées invalides
        {"bike_id": "bike-bad-coord", "lat": "abc", "lon": 2.35},
        # Rejeté : pas un dict
        "invalid-entry",
    ]

    report = transform_vehicles(raw, snapshot_ts)

    assert report.fetched_count == 8
    assert report.valid_count == 3
    assert report.rejected_count == 5

    by_id = report.vehicles_df.set_index("bike_id")
    assert by_id.loc["bike-1", "battery_percent"] == 15.0
    assert by_id.loc["bike-1", "battery_category"] == "critical"
    assert by_id.loc["bike-2", "vehicle_type_id"] == "unknown"
    assert bool(by_id.loc["bike-2", "is_available"]) is False
    assert bool(by_id.loc["bike-3", "is_disabled"]) is True

    assert report.kpis["total_vehicles"] == 3
    assert report.kpis["available_vehicles"] == 1
    assert report.kpis["disabled_vehicles"] == 1
    assert report.kpis["reserved_vehicles"] == 1
    assert report.kpis["critical_battery_vehicles"] == 1
    assert report.kpis["low_battery_vehicles"] == 1
    assert report.kpis["ok_battery_vehicles"] == 1
    assert report.kpis["avg_battery_percent"] == pytest.approx(41.67, abs=0.01)
    assert report.kpis["avg_range_km"] == pytest.approx(31.33, abs=0.01)


def test_compute_fleet_kpis_empty():
    kpis = compute_fleet_kpis(pd.DataFrame())
    assert kpis["total_vehicles"] == 0
    assert kpis["avg_battery_percent"] is None
    assert kpis["avg_range_km"] is None


def test_transform_weather_valid_and_invalid():
    ts = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)
    payload = {
        "latitude": 48.8566,
        "longitude": 2.3522,
        "current": {
            "time": "2026-12-04T10:00",
            "temperature_2m": 8.4,
            "relative_humidity_2m": 78,
            "precipitation": 0.2,
            "wind_speed_10m": 12.5,
        },
    }
    cleaned = transform_weather(payload, ts)
    assert cleaned is not None
    assert cleaned["temperature_c"] == 8.4
    assert cleaned["humidity_percent"] == 78.0
    assert cleaned["precipitation_mm"] == 0.2
    assert cleaned["wind_speed_kmh"] == 12.5

    # Fallback coords si hors bornes
    bad_coords = {"latitude": 999, "longitude": None, "current": {"temperature_2m": 10}}
    cleaned_fallback = transform_weather(bad_coords, ts)
    assert cleaned_fallback["latitude"] == 48.8566
    assert cleaned_fallback["longitude"] == 2.3522

    assert transform_weather(None, ts) is None
    assert transform_weather({"latitude": 48.85}, ts) is None
