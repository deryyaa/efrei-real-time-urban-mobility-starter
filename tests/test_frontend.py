"""Tests unitaires pour le client API et les utilitaires du dashboard Streamlit."""
from __future__ import annotations

from datetime import datetime, timezone

import pytest
import requests

from frontend.api_client import ApiClientError, MobilityApiClient
from frontend.utils import (
    BATTERY_COLORS,
    build_vehicle_popup_html,
    format_battery_label,
    format_timestamp,
    format_vehicle_status,
    get_battery_color,
)


class FakeHttpResponse:
    def __init__(self, payload, raise_json=False):
        self._payload = payload
        self._raise_json = raise_json

    def raise_for_status(self):
        pass

    def json(self):
        if self._raise_json:
            raise ValueError("invalid json")
        return self._payload


def test_api_client_endpoints(monkeypatch):
    client = MobilityApiClient(base_url="http://api.local:8000/")
    calls = []

    def fake_get(url, params=None, timeout=15):
        calls.append((url, params))
        if url.endswith("/api/vehicle-types"):
            return FakeHttpResponse({"vehicle_types": ["dott_bicycle"]})
        return FakeHttpResponse({"ok": True})

    monkeypatch.setattr(requests, "get", fake_get)

    assert client.get_health() == {"ok": True}
    assert client.get_kpis() == {"ok": True}
    assert client.get_vehicle_types() == ["dott_bicycle"]
    assert client.get_vehicles(battery_category="critical", limit=100) == {"ok": True}
    assert client.get_distributions() == {"ok": True}
    assert client.get_history(hours=12) == {"ok": True}
    assert any(c[0] == "http://api.local:8000/api/vehicles" and c[1]["battery_category"] == "critical" for c in calls)


def test_api_client_errors(monkeypatch):
    client = MobilityApiClient(base_url="http://api.local:8000")

    monkeypatch.setattr(
        requests,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.ConnectionError("refused")),
    )
    with pytest.raises(ApiClientError):
        client.get_kpis()

    monkeypatch.setattr(requests, "get", lambda *a, **kw: FakeHttpResponse(None, raise_json=True))
    with pytest.raises(ApiClientError):
        client.get_kpis()


def test_frontend_utils_colors_labels_and_popup():
    assert get_battery_color("critical") == BATTERY_COLORS["critical"]
    assert get_battery_color(None, 15.0) == BATTERY_COLORS["critical"]
    assert get_battery_color(None, 30.0) == BATTERY_COLORS["low"]
    assert get_battery_color(None, 80.0) == BATTERY_COLORS["ok"]
    assert get_battery_color(None, None) == BATTERY_COLORS["unknown"]

    assert "Critique" in format_battery_label("critical")
    assert format_battery_label(None) == "Inconnu"

    assert "04/12/2026" in format_timestamp("2026-12-04T10:30:00Z")
    assert "04/12/2026" in format_timestamp(datetime(2026, 12, 4, 10, 30, tzinfo=timezone.utc))
    assert format_timestamp(None) == "Non disponible"
    assert format_timestamp("raw-text") == "raw-text"

    assert format_vehicle_status({"is_disabled": True}) == "Désactivé"
    assert format_vehicle_status({"is_disabled": False, "is_reserved": True}) == "Réservé"
    assert format_vehicle_status({"is_available": True}) == "Disponible (estimé)"
    assert format_vehicle_status({}) == "Indisponible"

    html = build_vehicle_popup_html(
        {
            "bike_id": "<script>alert(1)</script>",
            "vehicle_type_id": "dott_bicycle",
            "battery_percent": 14.2,
            "battery_category": "critical",
            "range_km": 11.0,
            "is_available": True,
            "lat": 48.8566,
            "lon": 2.3522,
            "last_reported": "2026-12-04T10:00:00Z",
        }
    )
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "14.2 %" in html
    assert "11.0 km" in html
