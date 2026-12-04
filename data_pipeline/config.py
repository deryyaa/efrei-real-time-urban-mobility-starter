"""Configuration centralisée du pipeline ETL via variables d'environnement."""
from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _parse_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class PipelineConfig:
    """Paramètres d'exécution et de connexion du pipeline ETL."""

    city: str = "paris"
    weather_latitude: float = 48.8566
    weather_longitude: float = 2.3522
    request_timeout: int = 20
    max_retries: int = 3
    retry_delay_seconds: float = 1.5
    interval_seconds: int = 300

    # Bounding box Île-de-France pour écarter les coordonnées GPS aberrantes (ex. 0,0)
    min_lat: float = 48.50
    max_lat: float = 49.20
    min_lon: float = 1.80
    max_lon: float = 2.90

    # PostgreSQL
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "mobility"
    postgres_user: str = "mobility"
    postgres_password: str = ""

    # Cassandra
    cassandra_enabled: bool = True
    cassandra_hosts: tuple[str, ...] = ("localhost",)
    cassandra_port: int = 9042
    cassandra_keyspace: str = "mobility"
    cassandra_consistency: str = "ONE"
    cassandra_max_vehicle_rows: int = 5000

    log_level: str = "INFO"

    @classmethod
    def from_env(cls) -> "PipelineConfig":
        """Charge la configuration depuis les variables d'environnement."""
        hosts_raw = os.getenv("CASSANDRA_HOSTS", "localhost")
        hosts = tuple(h.strip() for h in hosts_raw.split(",") if h.strip()) or ("localhost",)

        return cls(
            city=os.getenv("MOBILITY_CITY", "paris").strip().lower(),
            weather_latitude=float(os.getenv("WEATHER_LATITUDE", "48.8566")),
            weather_longitude=float(os.getenv("WEATHER_LONGITUDE", "2.3522")),
            request_timeout=int(os.getenv("REQUEST_TIMEOUT", "20")),
            max_retries=int(os.getenv("ETL_MAX_RETRIES", "3")),
            retry_delay_seconds=float(os.getenv("ETL_RETRY_DELAY", "1.5")),
            interval_seconds=int(os.getenv("ETL_INTERVAL_SECONDS", "300")),
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
            postgres_db=os.getenv("POSTGRES_DB", "mobility"),
            postgres_user=os.getenv("POSTGRES_USER", "mobility"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", ""),
            cassandra_enabled=_parse_bool(os.getenv("CASSANDRA_ENABLED"), default=True),
            cassandra_hosts=hosts,
            cassandra_port=int(os.getenv("CASSANDRA_PORT", "9042")),
            cassandra_keyspace=os.getenv("CASSANDRA_KEYSPACE", "mobility"),
            cassandra_consistency=os.getenv("CASSANDRA_CONSISTENCY", "ONE").upper(),
            cassandra_max_vehicle_rows=int(os.getenv("CASSANDRA_MAX_VEHICLE_ROWS", "5000")),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        )
