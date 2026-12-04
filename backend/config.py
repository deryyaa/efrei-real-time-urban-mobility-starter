"""Configuration du backend FastAPI via variables d'environnement."""
from __future__ import annotations

import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _parse_bool(value: str | None, default: bool = True) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _parse_port(value: str | None, default: int) -> int:
    """Parse un port numérique ou une URL de service Kubernetes (ex. tcp://10.0.0.1:8000)."""
    if not value:
        return default
    raw = value.strip()
    if raw.isdigit():
        return int(raw)
    if ":" in raw:
        tail = raw.rsplit(":", 1)[-1]
        if tail.isdigit():
            return int(tail)
    return default


@dataclass(frozen=True)
class BackendConfig:
    """Paramètres d'exécution du serveur FastAPI et connexions BDD."""

    app_env: str = "development"
    log_level: str = "INFO"
    city: str = "paris"
    host: str = "0.0.0.0"
    port: int = 8000
    cors_origins: tuple[str, ...] = ("*",)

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

    @classmethod
    def from_env(cls) -> "BackendConfig":
        hosts_raw = os.getenv("CASSANDRA_HOSTS", "localhost")
        hosts = tuple(h.strip() for h in hosts_raw.split(",") if h.strip()) or ("localhost",)

        cors_raw = os.getenv("CORS_ORIGINS", "*")
        cors = tuple(o.strip() for o in cors_raw.split(",") if o.strip()) or ("*",)

        return cls(
            app_env=os.getenv("APP_ENV", "development"),
            log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
            city=os.getenv("MOBILITY_CITY", "paris").strip().lower(),
            host=os.getenv("BACKEND_HOST", "0.0.0.0"),
            port=_parse_port(os.getenv("BACKEND_PORT"), 8000),
            cors_origins=cors,
            postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
            postgres_port=_parse_port(os.getenv("POSTGRES_PORT"), 5432),
            postgres_db=os.getenv("POSTGRES_DB", "mobility"),
            postgres_user=os.getenv("POSTGRES_USER", "mobility"),
            postgres_password=os.getenv("POSTGRES_PASSWORD", ""),
            cassandra_enabled=_parse_bool(os.getenv("CASSANDRA_ENABLED"), default=True),
            cassandra_hosts=hosts,
            cassandra_port=_parse_port(os.getenv("CASSANDRA_PORT"), 9042),
            cassandra_keyspace=os.getenv("CASSANDRA_KEYSPACE", "mobility"),
            cassandra_consistency=os.getenv("CASSANDRA_CONSISTENCY", "ONE").upper(),
        )
