"""Orchestrateur du pipeline ETL (exécution ponctuelle, boucle périodique ou dry-run)."""
from __future__ import annotations

import argparse
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from data_pipeline.config import PipelineConfig
from data_pipeline.extract import ExtractionError, extract_vehicles, extract_weather
from data_pipeline.load import CassandraLoader, PostgresLoader
from data_pipeline.transform import transform_vehicles, transform_weather

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PipelineResult:
    """Compte-rendu structuré d'une exécution du pipeline."""

    run_id: UUID
    snapshot_ts: datetime
    status: str
    fetched_count: int
    valid_count: int
    rejected_count: int
    weather_ok: bool
    postgres_ok: bool
    cassandra_ok: bool
    duration_ms: int
    kpis: dict[str, Any]
    error_message: str | None = None


def run_once(
    config: PipelineConfig | None = None,
    *,
    dry_run: bool = False,
    postgres_loader: PostgresLoader | None = None,
    cassandra_loader: CassandraLoader | None = None,
) -> PipelineResult:
    """Exécute un cycle complet Extract -> Transform -> Load."""
    cfg = config or PipelineConfig.from_env()
    start = time.monotonic()
    run_id = uuid4()
    snapshot_ts = datetime.now(timezone.utc)
    errors: list[str] = []

    # 1. EXTRACT
    raw_vehicles: list[dict[str, Any]] = []
    vehicles_extracted = True
    try:
        raw_vehicles = extract_vehicles(
            max_retries=cfg.max_retries,
            retry_delay=cfg.retry_delay_seconds,
        )
    except ExtractionError as exc:
        vehicles_extracted = False
        errors.append(str(exc))
        logger.error("Extraction Dott échouée : %s", exc)

    raw_weather: dict[str, Any] | None = None
    try:
        raw_weather = extract_weather(
            latitude=cfg.weather_latitude,
            longitude=cfg.weather_longitude,
            timeout=cfg.request_timeout,
            max_retries=cfg.max_retries,
            retry_delay=cfg.retry_delay_seconds,
        )
    except ExtractionError as exc:
        errors.append(str(exc))
        logger.error("Extraction météo échouée : %s", exc)

    # 2. TRANSFORM
    report = transform_vehicles(
        raw_vehicles,
        snapshot_ts,
        min_lat=cfg.min_lat,
        max_lat=cfg.max_lat,
        min_lon=cfg.min_lon,
        max_lon=cfg.max_lon,
    )
    weather_clean = transform_weather(raw_weather, snapshot_ts)

    # 3. LOAD
    postgres_ok = False
    cassandra_ok = False

    if not dry_run:
        if cfg.cassandra_enabled and vehicles_extracted:
            c_loader = cassandra_loader or CassandraLoader(cfg)
            try:
                c_loader.load_snapshot(
                    run_id=run_id,
                    snapshot_ts=snapshot_ts,
                    vehicles_df=report.vehicles_df,
                    kpis=report.kpis,
                    weather=weather_clean,
                )
                cassandra_ok = True
            except Exception as exc:  # pragma: no cover - géré en intégration/mock
                errors.append(f"Cassandra: {exc}")
                logger.error("Erreur écriture Cassandra : %s", exc)
        elif not cfg.cassandra_enabled:
            cassandra_ok = True

        status = _compute_status(
            vehicles_extracted=vehicles_extracted,
            weather_ok=weather_clean is not None,
            cassandra_ok=cassandra_ok,
        )
        duration_ms = int((time.monotonic() - start) * 1000)
        error_message = " | ".join(errors) if errors else None

        pg_loader = postgres_loader or PostgresLoader(cfg)
        try:
            pg_loader.load_snapshot(
                run_id=run_id,
                snapshot_ts=snapshot_ts,
                vehicles_df=report.vehicles_df,
                kpis=report.kpis,
                weather=weather_clean,
                fetched_count=report.fetched_count,
                valid_count=report.valid_count,
                rejected_count=report.rejected_count,
                status=status,
                duration_ms=duration_ms,
                error_message=error_message,
            )
            postgres_ok = True
        except Exception as exc:
            errors.append(f"PostgreSQL: {exc}")
            logger.error("Erreur écriture PostgreSQL : %s", exc)
            status = "failed"
            error_message = " | ".join(errors)
    else:
        postgres_ok = True
        cassandra_ok = True
        status = _compute_status(
            vehicles_extracted=vehicles_extracted,
            weather_ok=weather_clean is not None,
            cassandra_ok=True,
        )
        duration_ms = int((time.monotonic() - start) * 1000)
        error_message = " | ".join(errors) if errors else None

    return PipelineResult(
        run_id=run_id,
        snapshot_ts=snapshot_ts,
        status=status,
        fetched_count=report.fetched_count,
        valid_count=report.valid_count,
        rejected_count=report.rejected_count,
        weather_ok=weather_clean is not None,
        postgres_ok=postgres_ok,
        cassandra_ok=cassandra_ok,
        duration_ms=duration_ms,
        kpis=report.kpis,
        error_message=error_message,
    )


def _compute_status(*, vehicles_extracted: bool, weather_ok: bool, cassandra_ok: bool) -> str:
    if not vehicles_extracted:
        return "failed"
    if weather_ok and cassandra_ok:
        return "success"
    return "partial"


def run_loop(config: PipelineConfig, *, interval_seconds: int | None = None, dry_run: bool = False) -> None:
    """Exécute le pipeline périodiquement selon l'intervalle configuré."""
    interval = interval_seconds if interval_seconds is not None else config.interval_seconds
    logger.info("Démarrage du pipeline ETL en boucle (intervalle=%ds, dry_run=%s)", interval, dry_run)
    while True:
        result = run_once(config, dry_run=dry_run)
        logger.info(
            "Cycle ETL terminé | run_id=%s status=%s valid=%d/%d critical=%d duration=%dms",
            result.run_id,
            result.status,
            result.valid_count,
            result.fetched_count,
            result.kpis.get("critical_battery_vehicles", 0),
            result.duration_ms,
        )
        time.sleep(max(10, interval))


def main(argv: list[str] | None = None) -> int:
    """Point d'entrée CLI du pipeline ETL."""
    parser = argparse.ArgumentParser(description="Pipeline ETL Urban Mobility (Dott + Open-Meteo)")
    parser.add_argument("--once", action="store_true", help="Exécute un seul cycle puis s'arrête")
    parser.add_argument("--loop", action="store_true", help="Exécute en boucle périodique")
    parser.add_argument("--interval", type=int, default=None, help="Intervalle entre deux cycles (secondes)")
    parser.add_argument("--dry-run", action="store_true", help="Extract + Transform sans écriture en base")
    args = parser.parse_args(argv)

    config = PipelineConfig.from_env()
    logging.basicConfig(
        level=getattr(logging, config.log_level, logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s - %(message)s",
    )

    if args.loop and not args.once:
        run_loop(config, interval_seconds=args.interval, dry_run=args.dry_run)
        return 0

    result = run_once(config, dry_run=args.dry_run)
    logger.info(
        "Exécution unique | status=%s valid=%d/%d avg_battery=%s%% critical=%d duration=%dms",
        result.status,
        result.valid_count,
        result.fetched_count,
        result.kpis.get("avg_battery_percent"),
        result.kpis.get("critical_battery_vehicles"),
        result.duration_ms,
    )
    return 0 if result.status in {"success", "partial"} else 1


if __name__ == "__main__":
    raise SystemExit(main())
