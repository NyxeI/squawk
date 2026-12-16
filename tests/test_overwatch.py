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
    assert s.overwatch == {"on": False, "pin": None, "radius_nm": 25, "zoom": 11, "centered": False,
                           "circles": [{"name": "Overhead", "priority": False, "radius_m": 500.0}],
                           "triggers": []}
    s.overwatch_on = True  # on, but no pin yet: the page must not track
    assert s.overwatch["on"] is False


def test_overwatch_roundtrip_and_clamping(tmp_path):
    s = _settings(tmp_path)
    s.overwatch_on, s.overwatch_pin = True, (50.03, 8.57)
    s.overwatch_radius, s.overwatch_zoom = 999, 3
    s.sync()
    s2 = _settings(tmp_path)
    ow = s2.overwatch
    assert (ow["on"], ow["pin"], ow["radius_nm"], ow["zoom"]) == (True, (50.03, 8.57), 250, 8)
    s2.overwatch_centered = True
    assert _settings(tmp_path).overwatch["centered"] is True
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
    view = {"lat": 48.0, "lon": 2.0, "radius_nm": 10.0}
    off = {"on": False, "pin": None, "radius_nm": 25, "zoom": 11}
    assert area_query(view, off) == coarse_query(48.0, 2.0, 10.0)
    on = {"on": True, "pin": (50.037, 8.562), "radius_nm": 25, "zoom": 11}
    lat, lon, r, _ = area_query(view, on)
    assert (lat, lon) == (50.0, 8.5)  # grid cell, not the exact pin
    assert distance_nm(lat, lon, 50.037, 8.562) + 25 <= r


def test_overwatch_circles_validated(tmp_path):
    s = _settings(tmp_path)
    s.overwatch_circles = [{"name": f"c{i}", "diameter_km": 2.0, "priority": True} for i in range(6)]
    assert [c["name"] for c in s.overwatch_circles] == ["c0", "c1", "c2", "c3"]  # 4 inner + watch = 5
    s.overwatch_circles = [{"name": "big", "diameter_km": 1e9, "priority": "yes"},
                           {"name": "tiny", "diameter_km": -3, "priority": True},
                           {"name": "<b>x\u0000y" * 5, "diameter_km": 1},
                           {"name": "nan", "diameter_km": float("nan")}]
    got = s.overwatch_circles
    assert got[0] == {"name": "big", "diameter_km": 100.0, "priority": False}
    assert got[1] == {"name": "tiny", "diameter_km": 0.1, "priority": True}
    assert len(got) == 3 and got[2]["name"] == "<b>xy<b>xy<b>xy<b>xy"  # 20 chars, page escapes
    s.overwatch_circles = [{"name": " ", "diameter_km": 1}]
    assert s.overwatch_circles == []
    s.overwatch_circles = [{"name": "big", "diameter_km": 100}]
    s.overwatch_radius = 1  # inner circles never reach past the watch circle
    assert s.overwatch["circles"][0]["radius_m"] == 1852
    for junk in ("not json", "{}", '"abc"', "[1, 2]", '[{"diameter_km": {}}]'):
        s.q.setValue("overwatch/circles", junk)
        assert s.overwatch_circles in ([{"name": "Overhead", "diameter_km": 1.0, "priority": False}], [])
    s.overwatch_circles = []
    assert _settings(tmp_path).overwatch_circles == []  # all removed stays removed


def test_overwatch_triggers_filtered(tmp_path):
    s = _settings(tmp_path)
    s.overwatch_triggers = ["emergency", "bogus", "military"]
    assert _settings(tmp_path).overwatch_triggers == ["military", "emergency"]
    s.q.setValue("overwatch/triggers", "military,<script>,fastjet")
    assert s.overwatch_triggers == ["military", "fastjet"]


def test_widget_alerts_trigger_inside_the_circle():
    """What makes the passive desktop widget pop up: a Track-first trigger, fresh, in the circle."""
    pytest.importorskip("PySide6.QtWebEngineWidgets", exc_type=ImportError)
    from squawk.app import widget_alerts
    ow = {"on": True, "pin": (50.0, 8.0), "radius_nm": 10, "triggers": ["military", "emergency"]}
    base = dict(military=False, emergency=False, category="A3", mach=None, seen_s=0.0, lon=8.0)
    ac = [dict(base, hex="a1", lat=50.1, military=True),     # 6 nm: inside
          dict(base, hex="a2", lat=50.3, military=True),     # 18 nm: outside
          dict(base, hex="a3", lat=50.1),                    # civil
          dict(base, hex="a4", lat=50.05, emergency=True),
          dict(base, hex="a5", lat=50.05, category="A6"),    # fast jet: not ticked here
          dict(base, hex="a6", lat=50.05, mach=1.2),         # supersonic: not ticked here
          dict(base, hex="a7", lat=50.05, military=True, seen_s=45.0)]  # stale (page greys it)
    assert widget_alerts(ac, ow) == {"a1", "a4"}
    assert widget_alerts(ac, dict(ow, triggers=["fastjet", "supersonic"])) == {"a5", "a6"}
    assert widget_alerts(ac, dict(ow, triggers=[])) == set()
    assert widget_alerts(ac, dict(ow, on=False, pin=None)) == set()


def test_widget_settings_roundtrip_and_clamping(tmp_path):
    s = _settings(tmp_path)
    assert (s.widget_on, s.widget_passive, s.widget_size, s.window_pos("widget")) == (False, False, 320, None)
    s.widget_on, s.widget_passive, s.widget_size = True, True, 5000
    s.set_window_pos("icon", 1748, -3)
    s.sync()
    s2 = _settings(tmp_path)
    assert (s2.widget_on, s2.widget_passive, s2.widget_size) == (True, True, 800)
    assert s2.window_pos("icon") == (1748, -3) and s2.window_pos("widget") is None
    s2.widget_size = 10
    assert s2.widget_size == 160
    s2.q.setValue("widget/widget_pos", "12,abc")
    assert s2.window_pos("widget") is None
