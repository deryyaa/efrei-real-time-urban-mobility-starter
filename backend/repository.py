"""Couche d'accès aux données PostgreSQL (courant) et Cassandra (historique)."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, Protocol

from backend.config import BackendConfig

logger = logging.getLogger(__name__)


class MobilityRepository(Protocol):
    """Interface du dépôt de données pour faciliter l'injection et les tests."""

    def check_postgres(self) -> bool: ...
    def check_cassandra(self) -> bool: ...
    def get_latest_ingestion(self) -> dict[str, Any] | None: ...
    def get_latest_weather(self) -> dict[str, Any] | None: ...
    def get_kpis(self) -> dict[str, Any]: ...
    def get_vehicles(
        self,
        *,
        min_battery: float | None = None,
        max_battery: float | None = None,
        battery_category: str | None = None,
        min_range_km: float | None = None,
        max_range_km: float | None = None,
        available_only: bool | None = None,
        is_disabled: bool | None = None,
        is_reserved: bool | None = None,
        vehicle_type: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]: ...
    def get_vehicle_by_id(self, bike_id: str) -> dict[str, Any] | None: ...
    def get_vehicle_types(self) -> list[str]: ...
    def get_distributions(self) -> dict[str, list[dict[str, Any]]]: ...
    def get_history(self, *, hours: int = 24, limit: int = 200) -> tuple[str, list[dict[str, Any]]]: ...


def compute_distribution_buckets(counts: list[tuple[str, int]], total: int) -> list[dict[str, Any]]:
    """Formate des tranches d'histogramme avec pourcentage arrondi à 2 décimales."""
    result: list[dict[str, Any]] = []
    for label, count in counts:
        pct = round((count / total) * 100.0, 2) if total > 0 else 0.0
        result.append({"label": label, "count": int(count), "percentage": pct})
    return result


class DatabaseMobilityRepository:
    """Implémentation concrète interrogeant PostgreSQL et Cassandra."""

    def __init__(self, config: BackendConfig) -> None:
        self.config = config
        self._cassandra_cluster = None
        self._cassandra_session = None

    def _pg_connect(self):
        import psycopg2

        return psycopg2.connect(
            host=self.config.postgres_host,
            port=self.config.postgres_port,
            dbname=self.config.postgres_db,
            user=self.config.postgres_user,
            password=self.config.postgres_password,
            connect_timeout=5,
        )

    def _get_cassandra_session(self):
        if not self.config.cassandra_enabled:
            return None
        if self._cassandra_session is not None:
            return self._cassandra_session

        from cassandra import ConsistencyLevel
        from cassandra.cluster import Cluster

        mapping = {
            "ONE": ConsistencyLevel.ONE,
            "QUORUM": ConsistencyLevel.QUORUM,
            "LOCAL_QUORUM": ConsistencyLevel.LOCAL_QUORUM,
            "ALL": ConsistencyLevel.ALL,
        }
        cluster = Cluster(
            contact_points=list(self.config.cassandra_hosts),
            port=self.config.cassandra_port,
            connect_timeout=5,
        )
        session = cluster.connect(self.config.cassandra_keyspace)
        session.default_consistency_level = mapping.get(
            self.config.cassandra_consistency.upper(),
            ConsistencyLevel.ONE,
        )
        self._cassandra_cluster = cluster
        self._cassandra_session = session
        return session

    def close(self) -> None:
        """Ferme proprement la session Cassandra à l'arrêt du serveur."""
        if self._cassandra_cluster is not None:
            try:
                self._cassandra_cluster.shutdown()
            except Exception as exc:  # pragma: no cover
                logger.warning("Erreur fermeture cluster Cassandra : %s", exc)
            finally:
                self._cassandra_cluster = None
                self._cassandra_session = None

    def check_postgres(self) -> bool:
        try:
            conn = self._pg_connect()
            try:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
                return True
            finally:
                conn.close()
        except Exception as exc:
            logger.warning("Healthcheck PostgreSQL KO : %s", exc)
            return False

    def check_cassandra(self) -> bool:
        if not self.config.cassandra_enabled:
            return False
        try:
            session = self._get_cassandra_session()
            if session is None:
                return False
            session.execute("SELECT release_version FROM system.local")
            return True
        except Exception as exc:
            logger.warning("Healthcheck Cassandra KO : %s", exc)
            self._cassandra_session = None
            return False

    def get_latest_ingestion(self) -> dict[str, Any] | None:
        from psycopg2.extras import RealDictCursor

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT run_id, snapshot_ts, status, vehicles_fetched,
                           vehicles_valid, vehicles_rejected, weather_fetched, duration_ms
                    FROM ingestion_runs
                    ORDER BY snapshot_ts DESC
                    LIMIT 1
                    """
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()

    def get_latest_weather(self) -> dict[str, Any] | None:
        from psycopg2.extras import RealDictCursor

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT snapshot_ts, observed_at, latitude, longitude,
                           temperature_c, humidity_percent, precipitation_mm, wind_speed_kmh
                    FROM weather_observations
                    ORDER BY snapshot_ts DESC
                    LIMIT 1
                    """
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()

    def get_kpis(self) -> dict[str, Any]:
        from psycopg2.extras import RealDictCursor

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        COUNT(*)::INT AS total_vehicles,
                        COALESCE(SUM(CASE WHEN is_available THEN 1 ELSE 0 END), 0)::INT AS available_vehicles,
                        COALESCE(SUM(CASE WHEN is_disabled THEN 1 ELSE 0 END), 0)::INT AS disabled_vehicles,
                        COALESCE(SUM(CASE WHEN is_reserved THEN 1 ELSE 0 END), 0)::INT AS reserved_vehicles,
                        COALESCE(SUM(CASE WHEN battery_category = 'critical' THEN 1 ELSE 0 END), 0)::INT AS critical_battery_vehicles,
                        COALESCE(SUM(CASE WHEN battery_category = 'low' THEN 1 ELSE 0 END), 0)::INT AS low_battery_vehicles,
                        COALESCE(SUM(CASE WHEN battery_category = 'ok' THEN 1 ELSE 0 END), 0)::INT AS ok_battery_vehicles,
                        COALESCE(SUM(CASE WHEN battery_category = 'unknown' THEN 1 ELSE 0 END), 0)::INT AS unknown_battery_vehicles,
                        ROUND(AVG(battery_percent)::NUMERIC, 2)::DOUBLE PRECISION AS avg_battery_percent,
                        ROUND(AVG(range_km)::NUMERIC, 2)::DOUBLE PRECISION AS avg_range_km
                    FROM vehicles_current
                    """
                )
                row = cur.fetchone()
                return dict(row) if row else {}
        finally:
            conn.close()

    def get_vehicles(
        self,
        *,
        min_battery: float | None = None,
        max_battery: float | None = None,
        battery_category: str | None = None,
        min_range_km: float | None = None,
        max_range_km: float | None = None,
        available_only: bool | None = None,
        is_disabled: bool | None = None,
        is_reserved: bool | None = None,
        vehicle_type: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> tuple[list[dict[str, Any]], int]:
        from psycopg2.extras import RealDictCursor

        where_clauses: list[str] = []
        params: list[Any] = []

        if min_battery is not None:
            where_clauses.append("battery_percent >= %s")
            params.append(min_battery)
        if max_battery is not None:
            where_clauses.append("battery_percent <= %s")
            params.append(max_battery)
        if battery_category is not None:
            where_clauses.append("battery_category = %s")
            params.append(battery_category)
        if min_range_km is not None:
            where_clauses.append("range_km >= %s")
            params.append(min_range_km)
        if max_range_km is not None:
            where_clauses.append("range_km <= %s")
            params.append(max_range_km)
        if available_only is True:
            where_clauses.append("is_available = TRUE")
        elif available_only is False:
            where_clauses.append("is_available = FALSE")
        if is_disabled is not None:
            where_clauses.append("is_disabled = %s")
            params.append(is_disabled)
        if is_reserved is not None:
            where_clauses.append("is_reserved = %s")
            params.append(is_reserved)
        if vehicle_type is not None:
            where_clauses.append("vehicle_type_id = %s")
            params.append(vehicle_type)

        where_sql = f"WHERE {' AND '.join(where_clauses)}" if where_clauses else ""

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    f"SELECT COUNT(*)::INT AS total FROM vehicles_current {where_sql}",
                    params,
                )
                total_matching = int(cur.fetchone()["total"])

                cur.execute(
                    f"""
                    SELECT bike_id, vehicle_type_id, lat, lon,
                           battery_percent, battery_category, range_km,
                           is_disabled, is_reserved, is_available,
                           last_reported, snapshot_ts
                    FROM vehicles_current
                    {where_sql}
                    ORDER BY battery_percent ASC NULLS LAST, bike_id ASC
                    LIMIT %s OFFSET %s
                    """,
                    [*params, limit, offset],
                )
                rows = [dict(r) for r in cur.fetchall()]
                return rows, total_matching
        finally:
            conn.close()

    def get_vehicle_by_id(self, bike_id: str) -> dict[str, Any] | None:
        from psycopg2.extras import RealDictCursor

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT bike_id, vehicle_type_id, lat, lon,
                           battery_percent, battery_category, range_km,
                           is_disabled, is_reserved, is_available,
                           last_reported, snapshot_ts
                    FROM vehicles_current
                    WHERE bike_id = %s
                    """,
                    (bike_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None
        finally:
            conn.close()

    def get_vehicle_types(self) -> list[str]:
        conn = self._pg_connect()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT DISTINCT vehicle_type_id
                    FROM vehicles_current
                    ORDER BY vehicle_type_id ASC
                    """
                )
                return [str(r[0]) for r in cur.fetchall()]
        finally:
            conn.close()

    def get_distributions(self) -> dict[str, list[dict[str, Any]]]:
        conn = self._pg_connect()
        try:
            with conn.cursor() as cur:
                cur.execute("SELECT COUNT(*)::INT FROM vehicles_current")
                total = int(cur.fetchone()[0])

                # 1. Catégories batterie
                cur.execute(
                    """
                    SELECT battery_category, COUNT(*)::INT
                    FROM vehicles_current
                    GROUP BY battery_category
                    """
                )
                cat_map = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                battery_categories = compute_distribution_buckets(
                    [
                        ("critical", cat_map.get("critical", 0)),
                        ("low", cat_map.get("low", 0)),
                        ("ok", cat_map.get("ok", 0)),
                        ("unknown", cat_map.get("unknown", 0)),
                    ],
                    total,
                )

                # 2. Histogramme batterie (tranches de 20 %)
                cur.execute(
                    """
                    SELECT
                        CASE
                            WHEN battery_percent IS NULL THEN 'Inconnu'
                            WHEN battery_percent < 20 THEN '0-20%'
                            WHEN battery_percent < 40 THEN '20-40%'
                            WHEN battery_percent < 60 THEN '40-60%'
                            WHEN battery_percent < 80 THEN '60-80%'
                            ELSE '80-100%'
                        END AS bucket,
                        COUNT(*)::INT
                    FROM vehicles_current
                    GROUP BY bucket
                    """
                )
                bat_map = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                battery_histogram = compute_distribution_buckets(
                    [
                        ("0-20%", bat_map.get("0-20%", 0)),
                        ("20-40%", bat_map.get("20-40%", 0)),
                        ("40-60%", bat_map.get("40-60%", 0)),
                        ("60-80%", bat_map.get("60-80%", 0)),
                        ("80-100%", bat_map.get("80-100%", 0)),
                        ("Inconnu", bat_map.get("Inconnu", 0)),
                    ],
                    total,
                )

                # 3. Histogramme autonomie (km)
                cur.execute(
                    """
                    SELECT
                        CASE
                            WHEN range_km IS NULL THEN 'Inconnu'
                            WHEN range_km < 10 THEN '0-10 km'
                            WHEN range_km < 25 THEN '10-25 km'
                            WHEN range_km < 45 THEN '25-45 km'
                            ELSE '45+ km'
                        END AS bucket,
                        COUNT(*)::INT
                    FROM vehicles_current
                    GROUP BY bucket
                    """
                )
                rng_map = {str(r[0]): int(r[1]) for r in cur.fetchall()}
                range_histogram = compute_distribution_buckets(
                    [
                        ("0-10 km", rng_map.get("0-10 km", 0)),
                        ("10-25 km", rng_map.get("10-25 km", 0)),
                        ("25-45 km", rng_map.get("25-45 km", 0)),
                        ("45+ km", rng_map.get("45+ km", 0)),
                        ("Inconnu", rng_map.get("Inconnu", 0)),
                    ],
                    total,
                )

                # 4. Répartition des statuts
                cur.execute(
                    """
                    SELECT
                        COALESCE(SUM(CASE WHEN is_available THEN 1 ELSE 0 END), 0)::INT,
                        COALESCE(SUM(CASE WHEN is_disabled THEN 1 ELSE 0 END), 0)::INT,
                        COALESCE(SUM(CASE WHEN is_reserved AND NOT is_disabled THEN 1 ELSE 0 END), 0)::INT
                    FROM vehicles_current
                    """
                )
                avail, disabled, reserved_only = cur.fetchone()
                status_breakdown = compute_distribution_buckets(
                    [
                        ("Disponible", int(avail)),
                        ("Désactivé", int(disabled)),
                        ("Réservé", int(reserved_only)),
                    ],
                    total,
                )

                # 5. Types de véhicules
                cur.execute(
                    """
                    SELECT vehicle_type_id, COUNT(*)::INT
                    FROM vehicles_current
                    GROUP BY vehicle_type_id
                    ORDER BY COUNT(*) DESC
                    """
                )
                vehicle_types = compute_distribution_buckets(
                    [(str(r[0]), int(r[1])) for r in cur.fetchall()],
                    total,
                )

                return {
                    "battery_categories": battery_categories,
                    "battery_histogram": battery_histogram,
                    "range_histogram": range_histogram,
                    "status_breakdown": status_breakdown,
                    "vehicle_types": vehicle_types,
                }
        finally:
            conn.close()

    def get_history(self, *, hours: int = 24, limit: int = 200) -> tuple[str, list[dict[str, Any]]]:
        """Lit l'historique des KPI depuis Cassandra (avec repli PostgreSQL si indisponible)."""
        since = datetime.now(timezone.utc) - timedelta(hours=hours)

        if self.config.cassandra_enabled:
            try:
                points = self._get_history_from_cassandra(since=since, limit=limit)
                return "cassandra", points
            except Exception as exc:
                logger.warning("Lecture historique Cassandra impossible, repli PostgreSQL : %s", exc)
                self._cassandra_session = None

        points = self._get_history_from_postgres(since=since, limit=limit)
        return "postgres", points

    def _get_history_from_cassandra(self, *, since: datetime, limit: int) -> list[dict[str, Any]]:
        session = self._get_cassandra_session()
        if session is None:
            raise RuntimeError("Session Cassandra indisponible")

        now_utc = datetime.now(timezone.utc)
        dates = []
        current_date = now_utc.date()
        start_date = since.date()
        while current_date >= start_date:
            dates.append(current_date)
            current_date -= timedelta(days=1)

        stmt = session.prepare(
            """
            SELECT snapshot_ts, total_vehicles, available_vehicles,
                   disabled_vehicles, reserved_vehicles,
                   critical_battery_vehicles, low_battery_vehicles, ok_battery_vehicles,
                   avg_battery_percent, avg_range_km,
                   temperature_c, humidity_percent, precipitation_mm, wind_speed_kmh
            FROM fleet_kpi_history
            WHERE city = ? AND snapshot_date = ? AND snapshot_ts >= ?
            ORDER BY snapshot_ts DESC
            LIMIT ?
            """
        )

        points: list[dict[str, Any]] = []
        for day in dates:
            rows = session.execute(stmt, (self.config.city, day, since, limit))
            for r in rows:
                ts = r.snapshot_ts
                if ts is not None and ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                points.append(
                    {
                        "snapshot_ts": ts,
                        "total_vehicles": r.total_vehicles or 0,
                        "available_vehicles": r.available_vehicles or 0,
                        "disabled_vehicles": r.disabled_vehicles or 0,
                        "reserved_vehicles": r.reserved_vehicles or 0,
                        "critical_battery_vehicles": r.critical_battery_vehicles or 0,
                        "low_battery_vehicles": r.low_battery_vehicles or 0,
                        "ok_battery_vehicles": r.ok_battery_vehicles or 0,
                        "avg_battery_percent": r.avg_battery_percent,
                        "avg_range_km": r.avg_range_km,
                        "temperature_c": r.temperature_c,
                        "humidity_percent": r.humidity_percent,
                        "precipitation_mm": r.precipitation_mm,
                        "wind_speed_kmh": r.wind_speed_kmh,
                    }
                )

        points.sort(key=lambda p: p["snapshot_ts"])
        return points[-limit:]

    def _get_history_from_postgres(self, *, since: datetime, limit: int) -> list[dict[str, Any]]:
        from psycopg2.extras import RealDictCursor

        conn = self._pg_connect()
        try:
            with conn.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(
                    """
                    SELECT
                        k.snapshot_ts,
                        k.total_vehicles,
                        k.available_vehicles,
                        k.disabled_vehicles,
                        k.reserved_vehicles,
                        k.critical_battery_vehicles,
                        k.low_battery_vehicles,
                        k.ok_battery_vehicles,
                        k.avg_battery_percent,
                        k.avg_range_km,
                        w.temperature_c,
                        w.humidity_percent,
                        w.precipitation_mm,
                        w.wind_speed_kmh
                    FROM fleet_kpi_snapshots k
                    LEFT JOIN weather_observations w ON w.run_id = k.run_id
                    WHERE k.snapshot_ts >= %s
                    ORDER BY k.snapshot_ts ASC
                    LIMIT %s
                    """,
                    (since, limit),
                )
                return [dict(r) for r in cur.fetchall()]
        finally:
            conn.close()
