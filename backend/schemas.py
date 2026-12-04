"""Modèles Pydantic pour la documentation OpenAPI et la validation des réponses."""
from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class HealthResponse(BaseModel):
    """État de santé global de l'API et de ses dépendances."""

    status: str = Field(..., examples=["healthy"])
    postgres: str = Field(..., examples=["up"])
    cassandra: str = Field(..., examples=["up"])
    last_ingestion_ts: datetime | None = None
    last_ingestion_status: str | None = None
    timestamp: datetime


class WeatherResponse(BaseModel):
    """Conditions météorologiques courantes à Paris (Open-Meteo)."""

    snapshot_ts: datetime | None = None
    observed_at: datetime | None = None
    latitude: float | None = None
    longitude: float | None = None
    temperature_c: float | None = None
    humidity_percent: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None


class KpiResponse(BaseModel):
    """Indicateurs métier agrégés de la flotte."""

    total_vehicles: int = 0
    available_vehicles: int = 0
    disabled_vehicles: int = 0
    reserved_vehicles: int = 0
    critical_battery_vehicles: int = 0
    low_battery_vehicles: int = 0
    ok_battery_vehicles: int = 0
    unknown_battery_vehicles: int = 0
    avg_battery_percent: float | None = None
    avg_range_km: float | None = None
    availability_rule: str = (
        "Estimation opérationnelle : véhicule non désactivé et non réservé "
        "(NOT is_disabled AND NOT is_reserved)."
    )
    last_ingestion_ts: datetime | None = None
    last_ingestion_status: str | None = None
    weather: WeatherResponse | None = None


class VehicleResponse(BaseModel):
    """Fiche détaillée d'un véhicule géolocalisé."""

    bike_id: str
    vehicle_type_id: str
    lat: float
    lon: float
    battery_percent: float | None = None
    battery_category: str
    range_km: float | None = None
    is_disabled: bool
    is_reserved: bool
    is_available: bool
    last_reported: datetime | None = None
    snapshot_ts: datetime | None = None


class VehicleListResponse(BaseModel):
    """Liste filtrée de véhicules avec métadonnées."""

    count: int
    total_matching: int
    filters_applied: dict[str, Any]
    last_ingestion_ts: datetime | None = None
    vehicles: list[VehicleResponse]


class DistributionBucket(BaseModel):
    """Tranche d'histogramme ou de répartition."""

    label: str
    count: int
    percentage: float


class StatsDistributionResponse(BaseModel):
    """Répartitions statistiques pour les graphiques du tableau de bord."""

    battery_categories: list[DistributionBucket]
    battery_histogram: list[DistributionBucket]
    range_histogram: list[DistributionBucket]
    status_breakdown: list[DistributionBucket]
    vehicle_types: list[DistributionBucket]
    last_ingestion_ts: datetime | None = None


class HistoryPointResponse(BaseModel):
    """Point horodaté d'évolution historique des KPI et de la météo."""

    snapshot_ts: datetime
    total_vehicles: int = 0
    available_vehicles: int = 0
    disabled_vehicles: int = 0
    reserved_vehicles: int = 0
    critical_battery_vehicles: int = 0
    low_battery_vehicles: int = 0
    ok_battery_vehicles: int = 0
    avg_battery_percent: float | None = None
    avg_range_km: float | None = None
    temperature_c: float | None = None
    humidity_percent: float | None = None
    precipitation_mm: float | None = None
    wind_speed_kmh: float | None = None


class HistoryResponse(BaseModel):
    """Série temporelle historique (source primaire : Cassandra)."""

    source: str = Field(..., examples=["cassandra"])
    city: str
    hours: int
    count: int
    points: list[HistoryPointResponse]


class VehicleTypesResponse(BaseModel):
    """Liste des types de véhicules présents dans la flotte."""

    vehicle_types: list[str]
