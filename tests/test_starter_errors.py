"""Tests complémentaires de gestion d'erreurs pour starter/api (dott_api et weather_api)."""
from __future__ import annotations

import pytest
import requests

from starter.api import dott_api, weather_api


class BadJsonResponse:
    def raise_for_status(self):
        pass

    def json(self):
        raise ValueError("not json")


class ListJsonResponse:
    def raise_for_status(self):
        pass

    def json(self):
        return ["unexpected-list"]


class OkResponse:
    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def test_dott_api_error_branches(monkeypatch):
    monkeypatch.setattr(
        dott_api.requests,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.Timeout("timeout")),
    )
    with pytest.raises(dott_api.GBFSError):
        dott_api.discover_feeds()

    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **kw: BadJsonResponse())
    with pytest.raises(dott_api.GBFSError):
        dott_api.discover_feeds()

    monkeypatch.setattr(dott_api.requests, "get", lambda *a, **kw: ListJsonResponse())
    with pytest.raises(dott_api.GBFSError):
        dott_api.discover_feeds()

    monkeypatch.setattr(dott_api, "discover_feeds", lambda: {"other_feed": "https://example.com"})
    with pytest.raises(dott_api.GBFSError):
        dott_api.get_feed("free_bike_status")

    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"bikes": "not-a-list"}})
    with pytest.raises(dott_api.GBFSError):
        dott_api.get_vehicles()

    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"stations": [{"station_id": "s1"}]}})
    assert len(dott_api.get_station_information()) == 1
    assert len(dott_api.get_station_status()) == 1

    monkeypatch.setattr(dott_api, "get_feed", lambda name: {"data": {"stations": "invalid"}})
    with pytest.raises(dott_api.GBFSError):
        dott_api.get_station_information()
    with pytest.raises(dott_api.GBFSError):
        dott_api.get_station_status()


def test_weather_api_error_branches(monkeypatch):
    monkeypatch.setattr(
        weather_api.requests,
        "get",
        lambda *a, **kw: (_ for _ in ()).throw(requests.ConnectionError("offline")),
    )
    with pytest.raises(weather_api.WeatherAPIError):
        weather_api.get_current_weather()

    monkeypatch.setattr(weather_api.requests, "get", lambda *a, **kw: BadJsonResponse())
    with pytest.raises(weather_api.WeatherAPIError):
        weather_api.get_current_weather()
