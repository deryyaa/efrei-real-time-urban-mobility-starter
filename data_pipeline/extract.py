"""Étape Extract : collecte robuste des flux Dott GBFS et Open-Meteo."""
from __future__ import annotations

import logging
import time
from typing import Any, Callable, TypeVar

from starter.api.dott_api import GBFSError, get_vehicles
from starter.api.weather_api import WeatherAPIError, get_current_weather

logger = logging.getLogger(__name__)
T = TypeVar("T")


class ExtractionError(RuntimeError):
    """Erreur irrécupérable lors de l'extraction d'une source externe."""


def _retry_call(
    func: Callable[[], T],
    *,
    source_name: str,
    max_retries: int = 3,
    retry_delay: float = 1.5,
) -> T:
    """Exécute un appel réseau avec tentatives répétées et backoff linéaire."""
    attempts = max(1, max_retries)
    last_exc: Exception | None = None

    for attempt in range(1, attempts + 1):
        try:
            return func()
        except (GBFSError, WeatherAPIError, RuntimeError) as exc:
            last_exc = exc
            logger.warning(
                "Échec extraction %s (tentative %d/%d) : %s",
                source_name,
                attempt,
                attempts,
                exc,
            )
            if attempt < attempts and retry_delay > 0:
                time.sleep(retry_delay * attempt)

    raise ExtractionError(
        f"Extraction impossible pour '{source_name}' après {attempts} tentative(s) : {last_exc}"
    ) from last_exc


def extract_vehicles(
    *,
    max_retries: int = 3,
    retry_delay: float = 1.5,
) -> list[dict[str, Any]]:
    """Récupère la liste brute des véhicules Dott à Paris."""
    vehicles = _retry_call(
        get_vehicles,
        source_name="dott_gbfs",
        max_retries=max_retries,
        retry_delay=retry_delay,
    )
    logger.info("Dott GBFS : %d véhicules bruts extraits", len(vehicles))
    return vehicles


def extract_weather(
    *,
    latitude: float = 48.8566,
    longitude: float = 2.3522,
    timeout: int = 20,
    max_retries: int = 3,
    retry_delay: float = 1.5,
) -> dict[str, Any]:
    """Récupère les conditions météo actuelles via Open-Meteo."""
    payload = _retry_call(
        lambda: get_current_weather(
            latitude=latitude,
            longitude=longitude,
            timeout=timeout,
        ),
        source_name="open_meteo",
        max_retries=max_retries,
        retry_delay=retry_delay,
    )
    logger.info("Open-Meteo : relevé météo extrait pour (%s, %s)", latitude, longitude)
    return payload
