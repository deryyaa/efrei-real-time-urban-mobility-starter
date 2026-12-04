"""Étape Transform : nettoyage, validation, normalisation et calcul de KPI."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

import pandas as pd

CRITICAL_BATTERY_THRESHOLD = 20.0
LOW_BATTERY_THRESHOLD = 40.0


@dataclass(frozen=True)
class TransformReport:
    """Résultat de la transformation des véhicules."""

    vehicles_df: pd.DataFrame
    fetched_count: int
    valid_count: int
    rejected_count: int
    kpis: dict[str, Any]


def normalize_battery_percent(raw_value: Any) -> float | None:
    """Normalise le niveau de batterie en pourcentage [0, 100].

    - Dans GBFS (current_fuel_percent), la valeur est habituellement dans [0, 1].
    - Si la source renvoie déjà un pourcentage dans ]1, 100], il est conservé.
    - Toute valeur négative, > 100, booléenne ou non numérique renvoie None.
    """
    if raw_value is None or isinstance(raw_value, bool):
        return None
    try:
        value = float(raw_value)
    except (TypeError, ValueError):
        return None

    if pd.isna(value) or value < 0.0 or value > 100.0:
        return None

    if value <= 1.0:
        value = value * 100.0

    return round(value, 2)


def classify_battery(battery_percent: float | None) -> str:
    """Classe le niveau de batterie selon les seuils du cahier des charges.

    - < 20 %        -> 'critical' (rouge)
    - [20 %, 40 %[  -> 'low'      (orange)
    - >= 40 %       -> 'ok'       (vert)
    - None          -> 'unknown'
    """
    if battery_percent is None or pd.isna(battery_percent):
        return "unknown"
    if battery_percent < CRITICAL_BATTERY_THRESHOLD:
        return "critical"
    if battery_percent < LOW_BATTERY_THRESHOLD:
        return "low"
    return "ok"


def normalize_range_km(raw_meters: Any) -> float | None:
    """Convertit l'autonomie de mètres en kilomètres (>= 0)."""
    if raw_meters is None or isinstance(raw_meters, bool):
        return None
    try:
        meters = float(raw_meters)
    except (TypeError, ValueError):
        return None

    if pd.isna(meters) or meters < 0.0:
        return None

    return round(meters / 1000.0, 2)


def parse_bool_flag(raw_value: Any, default: bool = False) -> bool:
    """Convertit proprement un indicateur GBFS (bool, int 0/1, str) en booléen."""
    if raw_value is None:
        return default
    if isinstance(raw_value, bool):
        return raw_value
    if isinstance(raw_value, (int, float)):
        if pd.isna(raw_value):
            return default
        return bool(int(raw_value))
    if isinstance(raw_value, str):
        normalized = raw_value.strip().lower()
        if normalized in {"true", "1", "yes", "y"}:
            return True
        if normalized in {"false", "0", "no", "n", ""}:
            return False
    return default


def parse_timestamp(raw_value: Any) -> datetime | None:
    """Convertit un timestamp UNIX (secondes) ou une chaîne ISO-8601 en datetime UTC."""
    if raw_value is None or isinstance(raw_value, bool):
        return None
    if isinstance(raw_value, datetime):
        if raw_value.tzinfo is None:
            return raw_value.replace(tzinfo=timezone.utc)
        return raw_value.astimezone(timezone.utc)
    if isinstance(raw_value, (int, float)):
        if pd.isna(raw_value) or raw_value <= 0:
            return None
        try:
            return datetime.fromtimestamp(float(raw_value), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    if isinstance(raw_value, str):
        text = raw_value.strip()
        if not text:
            return None
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            return None
    return None


def compute_is_available(is_disabled: bool, is_reserved: bool) -> bool:
    """Règle métier explicite de disponibilité estimée.

    Un véhicule est estimé disponible lorsqu'il n'est ni désactivé ni réservé.
    Cette règle constitue un indicateur opérationnel et non une garantie
    de disponibilité commerciale.
    """
    return (not is_disabled) and (not is_reserved)


def _parse_coordinate(raw_value: Any) -> float | None:
    if raw_value is None or isinstance(raw_value, bool):
        return None
    try:
        val = float(raw_value)
    except (TypeError, ValueError):
        return None
    if pd.isna(val):
        return None
    return val


def transform_vehicles(
    raw_vehicles: list[dict[str, Any]],
    snapshot_ts: datetime,
    *,
    min_lat: float = 48.50,
    max_lat: float = 49.20,
    min_lon: float = 1.80,
    max_lon: float = 2.90,
) -> TransformReport:
    """Valide, déduplique, normalise les véhicules et calcule les KPI agrégés."""
    fetched_count = len(raw_vehicles)
    cleaned_rows: list[dict[str, Any]] = []

    for item in raw_vehicles:
        if not isinstance(item, dict):
            continue

        raw_id = item.get("bike_id")
        bike_id = str(raw_id).strip() if raw_id is not None else ""
        if not bike_id:
            continue

        lat = _parse_coordinate(item.get("lat"))
        lon = _parse_coordinate(item.get("lon"))
        if lat is None or lon is None:
            continue
        if not (min_lat <= lat <= max_lat and min_lon <= lon <= max_lon):
            continue

        raw_type = item.get("vehicle_type_id")
        vehicle_type_id = str(raw_type).strip() if raw_type else "unknown"
        if not vehicle_type_id:
            vehicle_type_id = "unknown"

        battery_percent = normalize_battery_percent(item.get("current_fuel_percent"))
        battery_category = classify_battery(battery_percent)
        range_km = normalize_range_km(item.get("current_range_meters"))
        is_disabled = parse_bool_flag(item.get("is_disabled"), default=False)
        is_reserved = parse_bool_flag(item.get("is_reserved"), default=False)
        is_available = compute_is_available(is_disabled, is_reserved)
        last_reported = parse_timestamp(item.get("last_reported"))

        cleaned_rows.append(
            {
                "bike_id": bike_id,
                "vehicle_type_id": vehicle_type_id,
                "lat": round(lat, 6),
                "lon": round(lon, 6),
                "battery_percent": battery_percent,
                "battery_category": battery_category,
                "range_km": range_km,
                "is_disabled": is_disabled,
                "is_reserved": is_reserved,
                "is_available": is_available,
                "last_reported": last_reported,
                "snapshot_ts": snapshot_ts,
            }
        )

    columns = [
        "bike_id",
        "vehicle_type_id",
        "lat",
        "lon",
        "battery_percent",
        "battery_category",
        "range_km",
        "is_disabled",
        "is_reserved",
        "is_available",
        "last_reported",
        "snapshot_ts",
    ]
    df = pd.DataFrame(cleaned_rows, columns=columns)

    # Déduplication : on conserve la remontée la plus récente pour un même bike_id
    if not df.empty:
        df = df.sort_values(by="last_reported", ascending=False, na_position="last")
        df = df.drop_duplicates(subset=["bike_id"], keep="first").reset_index(drop=True)

    valid_count = len(df)
    rejected_count = fetched_count - valid_count
    kpis = compute_fleet_kpis(df)

    return TransformReport(
        vehicles_df=df,
        fetched_count=fetched_count,
        valid_count=valid_count,
        rejected_count=rejected_count,
        kpis=kpis,
    )


def compute_fleet_kpis(df: pd.DataFrame) -> dict[str, Any]:
    """Calcule les indicateurs métier agrégés de la flotte."""
    total = int(len(df))
    if total == 0:
        return {
            "total_vehicles": 0,
            "available_vehicles": 0,
            "disabled_vehicles": 0,
            "reserved_vehicles": 0,
            "critical_battery_vehicles": 0,
            "low_battery_vehicles": 0,
            "ok_battery_vehicles": 0,
            "unknown_battery_vehicles": 0,
            "avg_battery_percent": None,
            "avg_range_km": None,
        }

    battery_series = pd.to_numeric(df["battery_percent"], errors="coerce").dropna()
    range_series = pd.to_numeric(df["range_km"], errors="coerce").dropna()

    return {
        "total_vehicles": total,
        "available_vehicles": int(df["is_available"].sum()),
        "disabled_vehicles": int(df["is_disabled"].sum()),
        "reserved_vehicles": int(df["is_reserved"].sum()),
        "critical_battery_vehicles": int((df["battery_category"] == "critical").sum()),
        "low_battery_vehicles": int((df["battery_category"] == "low").sum()),
        "ok_battery_vehicles": int((df["battery_category"] == "ok").sum()),
        "unknown_battery_vehicles": int((df["battery_category"] == "unknown").sum()),
        "avg_battery_percent": round(float(battery_series.mean()), 2) if not battery_series.empty else None,
        "avg_range_km": round(float(range_series.mean()), 2) if not range_series.empty else None,
    }


def _safe_float(value: Any, *, min_val: float | None = None, max_val: float | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if pd.isna(num):
        return None
    if min_val is not None and num < min_val:
        return None
    if max_val is not None and num > max_val:
        return None
    return round(num, 2)


def transform_weather(
    raw_weather: dict[str, Any] | None,
    snapshot_ts: datetime,
) -> dict[str, Any] | None:
    """Nettoie et normalise la réponse Open-Meteo."""
    if not isinstance(raw_weather, dict):
        return None

    current = raw_weather.get("current")
    if not isinstance(current, dict):
        return None

    lat = _safe_float(raw_weather.get("latitude"), min_val=-90.0, max_val=90.0)
    lon = _safe_float(raw_weather.get("longitude"), min_val=-180.0, max_val=180.0)
    if lat is None or lon is None:
        lat, lon = 48.8566, 2.3522

    return {
        "snapshot_ts": snapshot_ts,
        "observed_at": parse_timestamp(current.get("time")),
        "latitude": lat,
        "longitude": lon,
        "temperature_c": _safe_float(current.get("temperature_2m"), min_val=-60.0, max_val=60.0),
        "humidity_percent": _safe_float(current.get("relative_humidity_2m"), min_val=0.0, max_val=100.0),
        "precipitation_mm": _safe_float(current.get("precipitation"), min_val=0.0),
        "wind_speed_kmh": _safe_float(current.get("wind_speed_10m"), min_val=0.0),
    }
