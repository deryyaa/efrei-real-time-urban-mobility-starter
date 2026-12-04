"""Fonctions utilitaires de mise en forme métier pour le dashboard Streamlit."""
from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

BATTERY_COLORS: dict[str, str] = {
    "critical": "#ef4444",  # Rouge : < 20 %
    "low": "#f97316",       # Orange : 20 % à < 40 %
    "ok": "#22c55e",        # Vert : >= 40 %
    "unknown": "#64748b",   # Gris : donnée absente
}

BATTERY_LABELS_FR: dict[str, str] = {
    "critical": "Critique (< 20 %)",
    "low": "Faible (20–40 %)",
    "ok": "Correct (≥ 40 %)",
    "unknown": "Inconnu",
}


def get_battery_color(category: str | None, battery_percent: float | None = None) -> str:
    """Retourne la couleur hexadécimale associée au niveau de batterie."""
    if category in BATTERY_COLORS:
        return BATTERY_COLORS[category]
    if battery_percent is None:
        return BATTERY_COLORS["unknown"]
    if battery_percent < 20.0:
        return BATTERY_COLORS["critical"]
    if battery_percent < 40.0:
        return BATTERY_COLORS["low"]
    return BATTERY_COLORS["ok"]


def format_battery_label(category: str | None) -> str:
    """Retourne le libellé lisible en français de la catégorie batterie."""
    if not category:
        return BATTERY_LABELS_FR["unknown"]
    return BATTERY_LABELS_FR.get(category, BATTERY_LABELS_FR["unknown"])


def format_timestamp(raw_ts: str | datetime | None) -> str:
    """Formate un horodatage ISO-8601 ou datetime pour l'affichage utilisateur."""
    if not raw_ts:
        return "Non disponible"
    if isinstance(raw_ts, datetime):
        return raw_ts.strftime("%d/%m/%Y %H:%M:%S UTC")
    try:
        normalized = raw_ts[:-1] + "+00:00" if raw_ts.endswith("Z") else raw_ts
        dt = datetime.fromisoformat(normalized)
        return dt.strftime("%d/%m/%Y %H:%M:%S UTC")
    except ValueError:
        return str(raw_ts)


def format_vehicle_status(vehicle: dict[str, Any]) -> str:
    """Décrit le statut opérationnel d'un véhicule."""
    if vehicle.get("is_disabled"):
        return "Désactivé"
    if vehicle.get("is_reserved"):
        return "Réservé"
    if vehicle.get("is_available"):
        return "Disponible (estimé)"
    return "Indisponible"


def build_vehicle_popup_html(vehicle: dict[str, Any]) -> str:
    """Construit la fiche HTML sécurisée (échappée) affichée au clic sur la carte."""
    bike_id = escape(str(vehicle.get("bike_id", "N/A")))
    vtype = escape(str(vehicle.get("vehicle_type_id", "unknown")))
    bat = vehicle.get("battery_percent")
    bat_str = f"{bat:.1f} %" if isinstance(bat, (int, float)) else "N/A"
    cat = format_battery_label(vehicle.get("battery_category"))
    color = get_battery_color(vehicle.get("battery_category"), bat)
    rng = vehicle.get("range_km")
    rng_str = f"{rng:.1f} km" if isinstance(rng, (int, float)) else "N/A"
    status = escape(format_vehicle_status(vehicle))
    reported = escape(format_timestamp(vehicle.get("last_reported")))
    lat = vehicle.get("lat")
    lon = vehicle.get("lon")
    coords = f"{lat:.5f}, {lon:.5f}" if isinstance(lat, (int, float)) and isinstance(lon, (int, float)) else "N/A"

    return (
        "<div style='font-family: sans-serif; font-size: 13px; min-width: 210px;'>"
        f"<div style='font-weight: 700; margin-bottom: 6px;'>Véhicule {bike_id}</div>"
        f"<div><b>Batterie :</b> <span style='color:{color}; font-weight:700;'>{bat_str}</span> ({escape(cat)})</div>"
        f"<div><b>Autonomie :</b> {rng_str}</div>"
        f"<div><b>Statut :</b> {status}</div>"
        f"<div><b>Type :</b> {vtype}</div>"
        f"<div><b>Position :</b> {coords}</div>"
        f"<div style='color:#64748b; font-size:11px; margin-top:4px;'>Dernière remontée : {reported}</div>"
        "</div>"
    )
