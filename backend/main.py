"""Application FastAPI exposant les données de mobilité urbaine et les métriques Prometheus."""
from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from backend.config import BackendConfig
from backend.metrics import (
    HTTP_ERRORS_TOTAL,
    HTTP_REQUEST_DURATION_SECONDS,
    HTTP_REQUESTS_TOTAL,
    update_fleet_metrics,
    update_health_metrics,
)
from backend.repository import DatabaseMobilityRepository, MobilityRepository
from backend.schemas import (
    HealthResponse,
    HistoryResponse,
    KpiResponse,
    StatsDistributionResponse,
    VehicleListResponse,
    VehicleResponse,
    VehicleTypesResponse,
    WeatherResponse,
)

logger = logging.getLogger(__name__)


def _resolve_route_label(request: Request) -> str:
    """Normalise le chemin pour éviter une explosion de cardinalité Prometheus."""
    route = request.scope.get("route")
    if route is not None and getattr(route, "path", None):
        return str(route.path)
    return request.url.path


def create_app(
    config: BackendConfig | None = None,
    repository: MobilityRepository | None = None,
) -> FastAPI:
    """Fabrique de l'application FastAPI (facilite l'injection de dépendances en tests)."""
    cfg = config or BackendConfig.from_env()
    repo = repository or DatabaseMobilityRepository(cfg)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        yield
        close_fn = getattr(repo, "close", None)
        if callable(close_fn):
            close_fn()

    app = FastAPI(
        title="EFREI Real-Time Urban Mobility Intelligence API",
        description=(
            "API REST de supervision temps réel de la flotte Dott Paris "
            "enrichie avec Open-Meteo (PostgreSQL + Cassandra)."
        ),
        version="1.0.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(cfg.cors_origins),
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.config = cfg
    app.state.repository = repo

    @app.middleware("http")
    async def prometheus_http_middleware(request: Request, call_next):
        start = time.perf_counter()
        status_code = 500
        try:
            response = await call_next(request)
            status_code = response.status_code
            return response
        finally:
            duration = time.perf_counter() - start
            endpoint = _resolve_route_label(request)
            method = request.method
            if endpoint != "/metrics":
                HTTP_REQUESTS_TOTAL.labels(
                    method=method,
                    endpoint=endpoint,
                    status_code=str(status_code),
                ).inc()
                HTTP_REQUEST_DURATION_SECONDS.labels(
                    method=method,
                    endpoint=endpoint,
                ).observe(duration)
                if status_code >= 400:
                    HTTP_ERRORS_TOTAL.labels(
                        method=method,
                        endpoint=endpoint,
                        status_code=str(status_code),
                    ).inc()

    def get_repo() -> MobilityRepository:
        return app.state.repository

    @app.get("/", tags=["System"])
    def root() -> dict[str, Any]:
        """Point d'entrée racine de l'API."""
        return {
            "service": "Real-Time Urban Mobility Intelligence API",
            "version": "1.0.0",
            "city": cfg.city,
            "docs": "/docs",
            "health": "/api/health",
            "metrics": "/metrics",
        }

    @app.get("/api/live", tags=["System"])
    def liveness() -> dict[str, str]:
        """Probe de vivacité Kubernetes (livenessProbe)."""
        return {"status": "alive"}

    @app.get("/api/health", response_model=HealthResponse, tags=["System"])
    def health(
        response: Response,
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> HealthResponse:
        """Probe de disponibilité Kubernetes (readinessProbe) et diagnostic BDD."""
        pg_ok = dep_repo.check_postgres()
        cass_ok = dep_repo.check_cassandra()

        last_ingestion = None
        if pg_ok:
            try:
                last_ingestion = dep_repo.get_latest_ingestion()
            except Exception as exc:
                logger.warning("Impossible de lire la dernière ingestion : %s", exc)

        last_ts = last_ingestion.get("snapshot_ts") if last_ingestion else None
        last_status = last_ingestion.get("status") if last_ingestion else None

        update_health_metrics(
            postgres_ok=pg_ok,
            cassandra_ok=cass_ok,
            last_ingestion_ts=last_ts,
        )

        if not pg_ok:
            overall = "unhealthy"
            response.status_code = 503
        elif cfg.cassandra_enabled and not cass_ok:
            overall = "degraded"
        else:
            overall = "healthy"

        return HealthResponse(
            status=overall,
            postgres="up" if pg_ok else "down",
            cassandra="up" if cass_ok else ("disabled" if not cfg.cassandra_enabled else "down"),
            last_ingestion_ts=last_ts,
            last_ingestion_status=last_status,
            timestamp=datetime.now(timezone.utc),
        )

    @app.get("/api/kpis", response_model=KpiResponse, tags=["Mobility"])
    def get_kpis(dep_repo: MobilityRepository = Depends(get_repo)) -> KpiResponse:
        """Retourne les KPI globaux de la flotte et la météo courante."""
        try:
            kpis = dep_repo.get_kpis()
            weather = dep_repo.get_latest_weather()
            last_ingestion = dep_repo.get_latest_ingestion()
        except Exception as exc:
            logger.error("Erreur lors du calcul des KPI : %s", exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc

        update_fleet_metrics(kpis)
        last_ts = last_ingestion.get("snapshot_ts") if last_ingestion else None
        last_status = last_ingestion.get("status") if last_ingestion else None

        return KpiResponse(
            total_vehicles=int(kpis.get("total_vehicles") or 0),
            available_vehicles=int(kpis.get("available_vehicles") or 0),
            disabled_vehicles=int(kpis.get("disabled_vehicles") or 0),
            reserved_vehicles=int(kpis.get("reserved_vehicles") or 0),
            critical_battery_vehicles=int(kpis.get("critical_battery_vehicles") or 0),
            low_battery_vehicles=int(kpis.get("low_battery_vehicles") or 0),
            ok_battery_vehicles=int(kpis.get("ok_battery_vehicles") or 0),
            unknown_battery_vehicles=int(kpis.get("unknown_battery_vehicles") or 0),
            avg_battery_percent=kpis.get("avg_battery_percent"),
            avg_range_km=kpis.get("avg_range_km"),
            last_ingestion_ts=last_ts,
            last_ingestion_status=last_status,
            weather=WeatherResponse(**weather) if weather else None,
        )

    def _query_vehicles(
        dep_repo: MobilityRepository,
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
    ) -> VehicleListResponse:
        if min_battery is not None and max_battery is not None and min_battery > max_battery:
            raise HTTPException(
                status_code=400,
                detail="min_battery ne peut pas être supérieur à max_battery",
            )
        if min_range_km is not None and max_range_km is not None and min_range_km > max_range_km:
            raise HTTPException(
                status_code=400,
                detail="min_range_km ne peut pas être supérieur à max_range_km",
            )

        try:
            vehicles, total_matching = dep_repo.get_vehicles(
                min_battery=min_battery,
                max_battery=max_battery,
                battery_category=battery_category,
                min_range_km=min_range_km,
                max_range_km=max_range_km,
                available_only=available_only,
                is_disabled=is_disabled,
                is_reserved=is_reserved,
                vehicle_type=vehicle_type,
                limit=limit,
                offset=offset,
            )
            last_ingestion = dep_repo.get_latest_ingestion()
        except Exception as exc:
            logger.error("Erreur lors de la lecture des véhicules : %s", exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc

        filters_applied = {
            k: v
            for k, v in {
                "min_battery": min_battery,
                "max_battery": max_battery,
                "battery_category": battery_category,
                "min_range_km": min_range_km,
                "max_range_km": max_range_km,
                "available_only": available_only,
                "is_disabled": is_disabled,
                "is_reserved": is_reserved,
                "vehicle_type": vehicle_type,
            }.items()
            if v is not None
        }

        return VehicleListResponse(
            count=len(vehicles),
            total_matching=total_matching,
            filters_applied=filters_applied,
            last_ingestion_ts=last_ingestion.get("snapshot_ts") if last_ingestion else None,
            vehicles=[VehicleResponse(**v) for v in vehicles],
        )

    @app.get("/api/vehicles", response_model=VehicleListResponse, tags=["Mobility"])
    def list_vehicles(
        min_battery: float | None = Query(default=None, ge=0.0, le=100.0),
        max_battery: float | None = Query(default=None, ge=0.0, le=100.0),
        battery_category: str | None = Query(
            default=None,
            pattern="^(critical|low|ok|unknown)$",
        ),
        min_range_km: float | None = Query(default=None, ge=0.0),
        max_range_km: float | None = Query(default=None, ge=0.0),
        available_only: bool | None = Query(default=None),
        is_disabled: bool | None = Query(default=None),
        is_reserved: bool | None = Query(default=None),
        vehicle_type: str | None = Query(default=None),
        limit: int = Query(default=1000, ge=1, le=10000),
        offset: int = Query(default=0, ge=0),
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> VehicleListResponse:
        """Retourne les véhicules courants avec filtres combinables."""
        return _query_vehicles(
            dep_repo,
            min_battery=min_battery,
            max_battery=max_battery,
            battery_category=battery_category,
            min_range_km=min_range_km,
            max_range_km=max_range_km,
            available_only=available_only,
            is_disabled=is_disabled,
            is_reserved=is_reserved,
            vehicle_type=vehicle_type,
            limit=limit,
            offset=offset,
        )

    @app.get("/api/vehicles/critical", response_model=VehicleListResponse, tags=["Mobility"])
    def list_critical_vehicles(
        limit: int = Query(default=1000, ge=1, le=10000),
        offset: int = Query(default=0, ge=0),
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> VehicleListResponse:
        """Cas d'usage prioritaire : véhicules avec batterie critique (< 20 %)."""
        return _query_vehicles(
            dep_repo,
            battery_category="critical",
            limit=limit,
            offset=offset,
        )

    @app.get("/api/vehicles/{bike_id}", response_model=VehicleResponse, tags=["Mobility"])
    def get_vehicle(
        bike_id: str,
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> VehicleResponse:
        """Retourne le détail complet d'un véhicule par son identifiant."""
        try:
            vehicle = dep_repo.get_vehicle_by_id(bike_id)
        except Exception as exc:
            logger.error("Erreur lecture véhicule %s : %s", bike_id, exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc

        if vehicle is None:
            raise HTTPException(status_code=404, detail=f"Véhicule '{bike_id}' introuvable")
        return VehicleResponse(**vehicle)

    @app.get("/api/vehicle-types", response_model=VehicleTypesResponse, tags=["Mobility"])
    def get_vehicle_types(
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> VehicleTypesResponse:
        """Retourne la liste des types de véhicules observés."""
        try:
            types = dep_repo.get_vehicle_types()
        except Exception as exc:
            logger.error("Erreur lecture types de véhicules : %s", exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc
        return VehicleTypesResponse(vehicle_types=types)

    @app.get("/api/weather/current", response_model=WeatherResponse, tags=["Weather"])
    def get_current_weather(
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> WeatherResponse:
        """Retourne le dernier relevé météorologique Open-Meteo pour Paris."""
        try:
            weather = dep_repo.get_latest_weather()
        except Exception as exc:
            logger.error("Erreur lecture météo : %s", exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc

        if weather is None:
            raise HTTPException(status_code=404, detail="Aucun relevé météorologique disponible")
        return WeatherResponse(**weather)

    @app.get("/api/stats/distributions", response_model=StatsDistributionResponse, tags=["Analytics"])
    def get_distributions(
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> StatsDistributionResponse:
        """Retourne les distributions pour les graphiques (batterie, autonomie, statuts, types)."""
        try:
            dist = dep_repo.get_distributions()
            last_ingestion = dep_repo.get_latest_ingestion()
        except Exception as exc:
            logger.error("Erreur calcul distributions : %s", exc)
            raise HTTPException(status_code=503, detail="Base de données temporairement indisponible") from exc

        return StatsDistributionResponse(
            battery_categories=dist["battery_categories"],
            battery_histogram=dist["battery_histogram"],
            range_histogram=dist["range_histogram"],
            status_breakdown=dist["status_breakdown"],
            vehicle_types=dist["vehicle_types"],
            last_ingestion_ts=last_ingestion.get("snapshot_ts") if last_ingestion else None,
        )

    @app.get("/api/history", response_model=HistoryResponse, tags=["Analytics"])
    def get_history(
        hours: int = Query(default=24, ge=1, le=168),
        limit: int = Query(default=200, ge=1, le=1000),
        dep_repo: MobilityRepository = Depends(get_repo),
    ) -> HistoryResponse:
        """Retourne l'évolution historique des KPI et de la météo (Cassandra en priorité)."""
        try:
            source, points = dep_repo.get_history(hours=hours, limit=limit)
        except Exception as exc:
            logger.error("Erreur lecture historique : %s", exc)
            raise HTTPException(status_code=503, detail="Historique temporairement indisponible") from exc

        return HistoryResponse(
            source=source,
            city=cfg.city,
            hours=hours,
            count=len(points),
            points=points,
        )

    @app.get("/metrics", tags=["Monitoring"])
    def prometheus_metrics() -> Response:
        """Expose les métriques Prometheus de l'API et de la flotte."""
        return Response(content=generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app


app = create_app()
