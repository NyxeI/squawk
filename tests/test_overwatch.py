# SPDX-License-Identifier: GPL-3.0-only
"""Overwatch: settings, pin validation at the bridge, and the blurred fetch area."""
import json

import pytest

from squawk.sources.base import coarse_query, distance_nm


def _settings(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QSettings
    from squawk.settings import Settings
    return Settings(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), keyring=None)


def test_overwatch_defaults_off_without_pin(tmp_path):
    s = _settings(tmp_path)
    assert s.overwatch == {"on": False, "pin": None, "radius_nm": 25, "zoom": 11}
    s.overwatch_on = True  # on, but no pin yet: the page must not track
    assert s.overwatch["on"] is False


def test_overwatch_roundtrip_and_clamping(tmp_path):
    s = _settings(tmp_path)
    s.overwatch_on, s.overwatch_pin = True, (50.03, 8.57)
    s.overwatch_radius, s.overwatch_zoom = 999, 3
    s.sync()
    s2 = _settings(tmp_path)
    assert s2.overwatch == {"on": True, "pin": (50.03, 8.57), "radius_nm": 250, "zoom": 8}
    s2.overwatch_pin = None
    assert s2.overwatch_pin is None and s2.overwatch["on"] is False
    s2.q.setValue("overwatch/lat", 91)
    s2.q.setValue("overwatch/lon", 8)
    assert s2.overwatch_pin is None


def test_bridge_pin_validation():
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QCoreApplication
    from squawk.bridge import Bridge
    QCoreApplication.instance() or QCoreApplication([])
    b = Bridge()
    got = []
    b.overwatchPinned.connect(lambda lat, lon: got.append((lat, lon)))
    b.placeOverwatch(json.dumps({"lat": 50.0, "lng": 8.5}))
    b.placeOverwatch(json.dumps({"lat": 10.0, "lng": 370.0}))  # wrapped world copy
    for bad in ['{"lat": NaN, "lng": 8}', '{"lat": 91, "lng": 8}', '{"lat": 50}', "junk",
                '{"lat": "x", "lng": 8}', "[]"]:
        b.placeOverwatch(bad)
    assert got == [(50.0, 8.5), (10.0, 10.0)]
    sel = []
    b.selected.connect(lambda h, auto: sel.append((h, auto)))
    b.select("3c6444")
    b.overwatchSelect("3c6444")
    b.overwatchSelect("<img>")
    assert sel == [("3c6444", False), ("3c6444", True)]


def test_overwatch_history_off_by_default(tmp_path):
    s = _settings(tmp_path)
    assert s.overwatch_history is False
    s.overwatch_history = True
    assert _settings(tmp_path).overwatch_history is True


def test_fetch_area_follows_blurred_pin_not_view():
    pytest.importorskip("PySide6.QtWebEngineWidgets", exc_type=ImportError)
    from squawk.app import area_query
    view = {"lat": 48.0, "lon": 2.0, "radius_nm": 10.0, "bbox": (47.9, 1.9, 48.1, 2.1)}
    off = {"on": False, "pin": None, "radius_nm": 25, "zoom": 11}
    assert area_query(view, off) == coarse_query(48.0, 2.0, 10.0, view["bbox"])
    on = {"on": True, "pin": (50.037, 8.562), "radius_nm": 25, "zoom": 11}
    lat, lon, r, _ = area_query(view, on)
    assert (lat, lon) == (50.0, 8.5)  # grid cell, not the exact pin
    assert distance_nm(lat, lon, 50.037, 8.562) + 25 <= r
