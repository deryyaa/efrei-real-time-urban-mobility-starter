"""Client HTTP vers le backend FastAPI."""
from __future__ import annotations

import os
from typing import Any

import requests


class ApiClientError(RuntimeError):
    """Erreur lors de l'appel à l'API backend FastAPI."""


class MobilityApiClient:
    """Client REST consommant tous les endpoints exposés par le backend."""

    def __init__(self, base_url: str | None = None, timeout: int = 15) -> None:
        raw_url = base_url or os.getenv("API_BASE_URL", "http://localhost:8000")
        self.base_url = raw_url.rstrip("/")
        self.timeout = timeout

    def _get(self, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        url = f"{self.base_url}{path}"
        cleaned_params = {k: v for k, v in (params or {}).items() if v is not None}
        try:
            response = requests.get(url, params=cleaned_params, timeout=self.timeout)
            response.raise_for_status()
            return response.json()
        except requests.RequestException as exc:
            raise ApiClientError(f"Erreur de communication avec l'API ({url}) : {exc}") from exc
        except ValueError as exc:
            raise ApiClientError(f"Réponse JSON invalide reçue de {url}") from exc

    def get_health(self) -> dict[str, Any]:
        return self._get("/api/health")

    def get_kpis(self) -> dict[str, Any]:
        return self._get("/api/kpis")

    def get_vehicle_types(self) -> list[str]:
        data = self._get("/api/vehicle-types")
        return list(data.get("vehicle_types", []))

    def get_vehicles(
        self,
        *,
        min_battery: float | None = None,
        max_battery: float | None = None,
        battery_category: str | None = None,
        min_range_km: float | None = None,
        available_only: bool | None = None,
        is_disabled: bool | None = None,
        is_reserved: bool | None = None,
        vehicle_type: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._get(
            "/api/vehicles",
            params={
                "min_battery": min_battery,
                "max_battery": max_battery,
                "battery_category": battery_category,
                "min_range_km": min_range_km,
                "available_only": available_only,
                "is_disabled": is_disabled,
                "is_reserved": is_reserved,
                "vehicle_type": vehicle_type,
                "limit": limit,
                "offset": offset,
            },
        )

    def get_distributions(self) -> dict[str, Any]:
        return self._get("/api/stats/distributions")

    def get_history(self, *, hours: int = 24, limit: int = 200) -> dict[str, Any]:
        return self._get("/api/history", params={"hours": hours, "limit": limit})
