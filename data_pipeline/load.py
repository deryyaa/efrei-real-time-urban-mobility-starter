"""Étape Load : persistance dans PostgreSQL (état courant) et Cassandra (historique)."""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any
from uuid import UUID

import pandas as pd

from data_pipeline.config import PipelineConfig

logger = logging.getLogger(__name__)


def _to_native_or_none(value: Any) -> Any:
    """Convertit les valeurs pandas/numpy (NaN, NaT, Timestamp) en types Python natifs."""
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.to_pydatetime()
    try:
        if pd.isna(value):
            return None
    except TypeError:
        pass
    return value


class PostgresLoader:
    """Charge l'état courant, les référentiels, la météo et les métadonnées dans PostgreSQL."""

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config

    def _connect(self):
        import psycopg2

        return psycopg2.connect(
            host=self.config.postgres_host,
            port=self.config.postgres_port,
            dbname=self.config.postgres_db,
            user=self.config.postgres_user,
            password=self.config.postgres_password,
            connect_timeout=10,
        )

    def load_snapshot(
        self,
        *,
        run_id: UUID,
        snapshot_ts: datetime,
        vehicles_df: pd.DataFrame,
        kpis: dict[str, Any],
        weather: dict[str, Any] | None,
        fetched_count: int,
        valid_count: int,
        rejected_count: int,
        status: str,
        duration_ms: int,
        error_message: str | None = None,
    ) -> None:
        """Persiste un snapshot complet de manière transactionnelle dans PostgreSQL."""
        from psycopg2.extras import execute_values

        conn = self._connect()
        try:
            with conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO ingestion_runs (
                            run_id, snapshot_ts, status,
                            vehicles_fetched, vehicles_valid, vehicles_rejected,
                            weather_fetched, error_message, duration_ms
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            str(run_id),
                            snapshot_ts,
                            status,
                            fetched_count,
                            valid_count,
                            rejected_count,
                            weather is not None,
                            error_message,
                            duration_ms,
                        ),
                    )

                    if not vehicles_df.empty:
                        unique_types = sorted(set(vehicles_df["vehicle_type_id"].astype(str)))
                        type_rows = [
                            (vtype, vtype.replace("_", " ").title(), snapshot_ts, snapshot_ts)
                            for vtype in unique_types
                        ]
                        execute_values(
                            cur,
                            """
                            INSERT INTO vehicle_types (vehicle_type_id, label, first_seen_at, last_seen_at)
                            VALUES %s
                            ON CONFLICT (vehicle_type_id)
                            DO UPDATE SET last_seen_at = EXCLUDED.last_seen_at
                            """,
                            type_rows,
                        )

                        # Remplacement atomique de l'état courant pour refléter exactement le dernier snapshot
                        cur.execute("DELETE FROM vehicles_current")

                        vehicle_rows = [
                            (
                                str(row["bike_id"]),
                                str(row["vehicle_type_id"]),
                                float(row["lat"]),
                                float(row["lon"]),
                                _to_native_or_none(row["battery_percent"]),
                                str(row["battery_category"]),
                                _to_native_or_none(row["range_km"]),
                                bool(row["is_disabled"]),
                                bool(row["is_reserved"]),
                                bool(row["is_available"]),
                                _to_native_or_none(row["last_reported"]),
                                snapshot_ts,
                                str(run_id),
                            )
                            for row in vehicles_df.to_dict(orient="records")
                        ]
                        execute_values(
                            cur,
                            """
                            INSERT INTO vehicles_current (
                                bike_id, vehicle_type_id, lat, lon,
                                battery_percent, battery_category, range_km,
                                is_disabled, is_reserved, is_available,
                                last_reported, snapshot_ts, run_id
                            )
                            VALUES %s
                            """,
                            vehicle_rows,
                            page_size=500,
                        )

                    if weather is not None:
                        cur.execute(
                            """
                            INSERT INTO weather_observations (
                                run_id, snapshot_ts, observed_at,
                                latitude, longitude,
                                temperature_c, humidity_percent,
                                precipitation_mm, wind_speed_kmh
                            )
                            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                            """,
                            (
                                str(run_id),
                                snapshot_ts,
                                weather.get("observed_at"),
                                weather.get("latitude"),
                                weather.get("longitude"),
                                weather.get("temperature_c"),
                                weather.get("humidity_percent"),
                                weather.get("precipitation_mm"),
                                weather.get("wind_speed_kmh"),
                            ),
                        )

                    cur.execute(
                        """
                        INSERT INTO fleet_kpi_snapshots (
                            run_id, snapshot_ts,
                            total_vehicles, available_vehicles,
                            disabled_vehicles, reserved_vehicles,
                            critical_battery_vehicles, low_battery_vehicles,
                            ok_battery_vehicles, unknown_battery_vehicles,
                            avg_battery_percent, avg_range_km
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                        """,
                        (
                            str(run_id),
                            snapshot_ts,
                            kpis["total_vehicles"],
                            kpis["available_vehicles"],
                            kpis["disabled_vehicles"],
                            kpis["reserved_vehicles"],
                            kpis["critical_battery_vehicles"],
                            kpis["low_battery_vehicles"],
                            kpis["ok_battery_vehicles"],
                            kpis["unknown_battery_vehicles"],
                            kpis["avg_battery_percent"],
                            kpis["avg_range_km"],
                        ),
                    )
            logger.info(
                "PostgreSQL : snapshot %s chargé (%d véhicules)",
                run_id,
                len(vehicles_df),
            )
        finally:
            conn.close()


class CassandraLoader:
    """Historise les KPI et snapshots véhicules dans Apache Cassandra."""

    def __init__(self, config: PipelineConfig) -> None:
        self.config = config

    def _get_consistency_level(self):
        from cassandra import ConsistencyLevel

        mapping = {
            "ONE": ConsistencyLevel.ONE,
            "QUORUM": ConsistencyLevel.QUORUM,
            "LOCAL_QUORUM": ConsistencyLevel.LOCAL_QUORUM,
            "ALL": ConsistencyLevel.ALL,
        }
        return mapping.get(self.config.cassandra_consistency.upper(), ConsistencyLevel.ONE)

    def _connect(self):
        from cassandra.cluster import Cluster

        cluster = Cluster(
            contact_points=list(self.config.cassandra_hosts),
            port=self.config.cassandra_port,
        )
        session = cluster.connect(self.config.cassandra_keyspace)
        session.default_consistency_level = self._get_consistency_level()
        return cluster, session

    def load_snapshot(
        self,
        *,
        run_id: UUID,
        snapshot_ts: datetime,
        vehicles_df: pd.DataFrame,
        kpis: dict[str, Any],
        weather: dict[str, Any] | None,
    ) -> int:
        """Écrit les KPI historiques et le snapshot véhicules dans Cassandra."""
        from cassandra.concurrent import execute_concurrent_with_args

        cluster, session = self._connect()
        try:
            snapshot_date = snapshot_ts.date()
            city = self.config.city

            kpi_stmt = session.prepare(
                """
                INSERT INTO fleet_kpi_history (
                    city, snapshot_date, snapshot_ts, run_id,
                    total_vehicles, available_vehicles, disabled_vehicles, reserved_vehicles,
                    critical_battery_vehicles, low_battery_vehicles,
                    ok_battery_vehicles, unknown_battery_vehicles,
                    avg_battery_percent, avg_range_km,
                    temperature_c, humidity_percent, precipitation_mm, wind_speed_kmh
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            )
            kpi_stmt.consistency_level = self._get_consistency_level()

            session.execute(
                kpi_stmt,
                (
                    city,
                    snapshot_date,
                    snapshot_ts,
                    run_id,
                    kpis["total_vehicles"],
                    kpis["available_vehicles"],
                    kpis["disabled_vehicles"],
                    kpis["reserved_vehicles"],
                    kpis["critical_battery_vehicles"],
                    kpis["low_battery_vehicles"],
                    kpis["ok_battery_vehicles"],
                    kpis["unknown_battery_vehicles"],
                    kpis["avg_battery_percent"],
                    kpis["avg_range_km"],
                    weather.get("temperature_c") if weather else None,
                    weather.get("humidity_percent") if weather else None,
                    weather.get("precipitation_mm") if weather else None,
                    weather.get("wind_speed_kmh") if weather else None,
                ),
            )

            if vehicles_df.empty:
                return 0

            # Limitation configurable pour éviter de saturer une petite VM lors de gros snapshots
            limited_df = vehicles_df.head(self.config.cassandra_max_vehicle_rows)
            records = limited_df.to_dict(orient="records")

            day_stmt = session.prepare(
                """
                INSERT INTO vehicle_snapshots_by_day (
                    city, snapshot_date, snapshot_ts, bike_id, run_id,
                    vehicle_type_id, lat, lon, battery_percent, battery_category,
                    range_km, is_disabled, is_reserved, is_available, last_reported
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            )
            day_stmt.consistency_level = self._get_consistency_level()

            bike_stmt = session.prepare(
                """
                INSERT INTO vehicle_history_by_bike (
                    bike_id, snapshot_ts, run_id,
                    vehicle_type_id, lat, lon, battery_percent, battery_category,
                    range_km, is_disabled, is_reserved, is_available
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """
            )
            bike_stmt.consistency_level = self._get_consistency_level()

            day_params = [
                (
                    city,
                    snapshot_date,
                    snapshot_ts,
                    str(r["bike_id"]),
                    run_id,
                    str(r["vehicle_type_id"]),
                    float(r["lat"]),
                    float(r["lon"]),
                    _to_native_or_none(r["battery_percent"]),
                    str(r["battery_category"]),
                    _to_native_or_none(r["range_km"]),
                    bool(r["is_disabled"]),
                    bool(r["is_reserved"]),
                    bool(r["is_available"]),
                    _to_native_or_none(r["last_reported"]),
                )
                for r in records
            ]

            bike_params = [
                (
                    str(r["bike_id"]),
                    snapshot_ts,
                    run_id,
                    str(r["vehicle_type_id"]),
                    float(r["lat"]),
                    float(r["lon"]),
                    _to_native_or_none(r["battery_percent"]),
                    str(r["battery_category"]),
                    _to_native_or_none(r["range_km"]),
                    bool(r["is_disabled"]),
                    bool(r["is_reserved"]),
                    bool(r["is_available"]),
                )
                for r in records
            ]

            execute_concurrent_with_args(session, day_stmt, day_params, concurrency=50)
            execute_concurrent_with_args(session, bike_stmt, bike_params, concurrency=50)

            logger.info(
                "Cassandra (%s) : snapshot %s historisé (%d véhicules)",
                self.config.cassandra_consistency,
                run_id,
                len(records),
            )
            return len(records)
        finally:
            cluster.shutdown()
