# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path

import pytest

from skytrack.backoff import Backoff
from skytrack.sources.adsbx_v2 import ADSB_FI, ADSB_LOL, AIRPLANES_LIVE, ADSBXSource, parse_adsbx
from skytrack.sources.base import RateLimiter, classify_query
from skytrack.sources.mock import MockSource, distance_nm
from skytrack.sources.opensky import clamp_bbox, parse_opensky

FX = Path(__file__).parent / "fixtures"
KEYS = {"hex", "callsign", "reg", "type", "desc", "operator", "lat", "lon", "alt_ft",
        "on_ground", "gs_kt", "track_deg", "vrate_fpm", "squawk", "emergency", "military",
        "category", "seen_s", "source"}


def load(name):
    return json.loads((FX / name).read_text())


def check_model(a):
    assert set(a) == KEYS
    assert a["hex"] == a["hex"].lower()
    assert isinstance(a["lat"], float) and isinstance(a["lon"], float)
    assert a["alt_ft"] is None or isinstance(a["alt_ft"], int)
    assert a["callsign"] is None or a["callsign"] == a["callsign"].strip()


# ------------------------------------------------------------------ ADSBx v2
@pytest.mark.parametrize("name", ["adsblol_area.json", "adsbfi_area.json"])
def test_live_fixtures_parse(name):
    raw = load(name)
    items = raw.get("ac") or raw.get("aircraft")
    out = parse_adsbx(raw, "x")
    assert out and len(out) == sum(1 for a in items if "lat" in a)
    for a in out:
        check_model(a)


def test_adsbfi_uses_legacy_key():
    assert "aircraft" in load("adsbfi_area.json")


def test_legacy_aircraft_key():
    out = parse_adsbx(load("legacy_aircraft_key.json"), "adsb.fi")
    assert len(out) == 1
    a = out[0]
    assert a["callsign"] == "PGT95RT" and a["reg"] == "TC-DCL" and a["alt_ft"] == 35000
    assert a["seen_s"] == 0.9 and a["source"] == "adsb.fi"


def test_edge_cases():
    out = {a["hex"]: a for a in parse_adsbx(load("adsbx_edge_cases.json"), "adsb.lol")}
    assert "400abc" not in out  # no position -> dropped
    for a in out.values():
        check_model(a)
    g = out["3c6444"]  # uppercase hex lowered, "ground" altitude
    assert g["on_ground"] is True and g["alt_ft"] is None and g["callsign"] == "DLH9AB"
    m = out["ae1234"]
    assert m["military"] and m["emergency"] and m["track_deg"] == 0.0  # heading fallback keeps 0
    n = out["4ca123"]  # alt_geom / geom_rate fallbacks, sparse record
    assert n["alt_ft"] == 12000 and n["vrate_fpm"] == -640 and n["callsign"] is None
    assert n["seen_s"] == 3.0 and n["gs_kt"] is None and n["track_deg"] is None
    assert out["~2a0b00"]["alt_ft"] == 3500
    r = out["4b1abc"]
    assert r["emergency"] and r["callsign"] is None  # 7600 squawk, blank callsign


def test_bad_payloads():
    assert parse_adsbx(None, "x") == []
    assert parse_adsbx({"ac": None}, "x") == []
    assert parse_adsbx({"msg": "No error"}, "x") == []
    assert len(parse_adsbx({"hex": "abc123", "lat": 1, "lon": 2}, "x")) == 1


def test_url_templates():
    assert ADSBXSource(ADSB_LOL).area_url(50.03, 8.56, 99.2) == \
        "https://api.adsb.lol/v2/lat/50.0300/lon/8.5600/dist/100"
    assert ADSBXSource(AIRPLANES_LIVE).area_url(50, 8, 900) == \
        "https://api.airplanes.live/v2/point/50.0000/8.0000/250"
    assert ADSB_FI.reg == "/v2/registration/{q}"


def test_classify_query():
    assert classify_query("4B906C")[0] == ("hex", "4b906c")
    assert classify_query("tc-dcl")[0] == ("reg", "TC-DCL")
    assert classify_query(" pgt95rt ")[0] == ("callsign", "PGT95RT")
    assert classify_query("") == []


# ------------------------------------------------------------------ OpenSky
def test_opensky_fixture():
    raw = load("opensky_area.json")
    out = parse_opensky(raw)
    assert len(out) == len(raw["states"])
    for a in out:
        check_model(a)
        assert a["source"] == "opensky"


def test_opensky_conversion():
    now = 1000
    s = ["3c4a10", "DLH519  ", "Germany", 998, 999, 8.2, 50.05, 3345.18, False, 156.31,
         69.18, -0.33, None, 3535.68, "7700", False, 0, 4]
    a = parse_opensky({"time": now, "states": [s]})[0]
    assert a["alt_ft"] == 10975 and a["gs_kt"] == pytest.approx(303.8, abs=0.1)
    assert a["vrate_fpm"] == -65 and a["category"] == "A3" and a["emergency"]
    assert a["seen_s"] == 1 and a["callsign"] == "DLH519"
    ground = ["abc123", None, "X", 1, 1, 8.0, 50.0, None, True, 0, 250, None, None, None,
              None, False, 0]  # 17 fields: non-extended response
    g = parse_opensky({"time": 1, "states": [ground]})[0]
    assert g["on_ground"] and g["alt_ft"] is None and g["category"] is None
    nopos = ["abc124", "X", "X", 1, 1, None, None] + [None] * 11
    assert parse_opensky({"time": 1, "states": [nopos]}) == []
    assert parse_opensky({"time": 1, "states": None}) == []


def test_clamp_bbox():
    s, w, n, e = clamp_bbox(50, 8, 600, (40, -10, 60, 30))
    assert n - s == pytest.approx(2 * 250 / 60)
    assert clamp_bbox(50, 8, 10, (49.9, 7.9, 50.1, 8.1)) == (49.9, 7.9, 50.1, 8.1)


# ------------------------------------------------------------------ backoff & limiter
def test_backoff():
    b = Backoff(cap_s=60)
    assert [b.fail(5) for _ in range(5)] == [10, 20, 40, 60, 60]
    b.success()
    assert not b.active and b.fail(5) == 10
    assert b.fail(5, retry_after=300) == 300  # server wish beats the cap


def test_rate_limiter(monkeypatch):
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr("skytrack.sources.base.time.monotonic", lambda: clock[0])

    def fake_sleep(s):
        sleeps.append(s)
        clock[0] += s
    monkeypatch.setattr("skytrack.sources.base.time.sleep", fake_sleep)
    rl = RateLimiter(1.0)
    rl.wait()
    clock[0] += 0.3
    rl.wait()
    clock[0] += 2
    rl.wait()
    assert sleeps == [pytest.approx(0.7)]


# ------------------------------------------------------------------ mock
def test_mock_moves_and_filters():
    m = MockSource(count=200)
    a0 = {a["hex"]: a for a in m.all(0)}
    a1 = {a["hex"]: a for a in m.all(60)}
    moved = [h for h in a0 if not a0[h]["on_ground"] and (a0[h]["lat"], a0[h]["lon"]) != (a1[h]["lat"], a1[h]["lon"])]
    assert len(moved) > 150
    # one minute at gs knots ~= gs/60 nm
    h = moved[0]
    d = distance_nm(a0[h]["lat"], a0[h]["lon"], a1[h]["lat"], a1[h]["lon"])
    assert d == pytest.approx(a0[h]["gs_kt"] / 60, rel=0.05)
    near = m.fetch_area(50.04, 8.56, 30, (0, 0, 0, 0))
    assert near and all(distance_nm(50.04, 8.56, a["lat"], a["lon"]) <= 30 for a in near)
    assert any(a["emergency"] for a in m.all(0))
    assert m.lookup("mayday1")[0]["squawk"] == "7700"
