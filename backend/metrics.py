"""Métriques Prometheus techniques et métier exposées sur /metrics."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from prometheus_client import Counter, Gauge, Histogram

HTTP_REQUESTS_TOTAL = Counter(
    "mobility_http_requests_total",
    "Nombre total de requêtes HTTP traitées par le backend FastAPI",
    ["method", "endpoint", "status_code"],
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "mobility_http_request_duration_seconds",
    "Latence des requêtes HTTP du backend FastAPI en secondes",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)

HTTP_ERRORS_TOTAL = Counter(
    "mobility_http_errors_total",
    "Nombre total de réponses HTTP en erreur (4xx et 5xx)",
    ["method", "endpoint", "status_code"],
)

POSTGRES_UP = Gauge(
    "mobility_postgres_up",
    "Disponibilité de PostgreSQL (1=up, 0=down)",
)

CASSANDRA_UP = Gauge(
    "mobility_cassandra_up",
    "Disponibilité de Cassandra (1=up, 0=down)",
)

LAST_INGESTION_TIMESTAMP = Gauge(
    "mobility_last_ingestion_timestamp_seconds",
    "Timestamp UNIX de la dernière ingestion ETL",
)

LAST_INGESTION_AGE_SECONDS = Gauge(
    "mobility_last_ingestion_age_seconds",
    "Ancienneté en secondes de la dernière ingestion ETL",
)

FLEET_TOTAL_VEHICLES = Gauge(
    "mobility_fleet_total_vehicles",
    "Nombre total de véhicules suivis dans le dernier snapshot",
)

FLEET_AVAILABLE_VEHICLES = Gauge(
    "mobility_fleet_available_vehicles",
    "Nombre de véhicules estimés disponibles dans le dernier snapshot",
)

FLEET_CRITICAL_VEHICLES = Gauge(
    "mobility_fleet_critical_battery_vehicles",
    "Nombre de véhicules avec batterie critique (< 20 %)",
)

FLEET_AVG_BATTERY_PERCENT = Gauge(
    "mobility_fleet_avg_battery_percent",
    "Niveau moyen de batterie de la flotte (%)",
)


def update_health_metrics(
    *,
    postgres_ok: bool,
    cassandra_ok: bool,
    last_ingestion_ts: datetime | None,
) -> None:
    """Met à jour les jauges Prometheus de disponibilité et de fraîcheur ETL."""
    POSTGRES_UP.set(1.0 if postgres_ok else 0.0)
    CASSANDRA_UP.set(1.0 if cassandra_ok else 0.0)

    if last_ingestion_ts is not None:
        ts = last_ingestion_ts
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        epoch = ts.timestamp()
        age = max(0.0, datetime.now(timezone.utc).timestamp() - epoch)
        LAST_INGESTION_TIMESTAMP.set(epoch)
        LAST_INGESTION_AGE_SECONDS.set(age)


def update_fleet_metrics(kpis: dict[str, Any]) -> None:
    """Met à jour les jauges Prometheus liées à l'état de la flotte."""
    FLEET_TOTAL_VEHICLES.set(float(kpis.get("total_vehicles") or 0))
    FLEET_AVAILABLE_VEHICLES.set(float(kpis.get("available_vehicles") or 0))
    FLEET_CRITICAL_VEHICLES.set(float(kpis.get("critical_battery_vehicles") or 0))
    avg_bat = kpis.get("avg_battery_percent")
    if avg_bat is not None:
        FLEET_AVG_BATTERY_PERCENT.set(float(avg_bat))
