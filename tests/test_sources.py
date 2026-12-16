# SPDX-License-Identifier: GPL-3.0-only
import json
from pathlib import Path

import pytest

from squawk.backoff import Backoff
from squawk.sources.adsbx_v2 import ADSB_FI, ADSB_LOL, AIRPLANES_LIVE, ADSBXSource, parse_adsbx
from squawk.sources.base import RateLimiter, SourceError, classify_query
from squawk.sources.mock import MockSource, distance_nm
from squawk.sources.opensky import parse_opensky

FX = Path(__file__).parent / "fixtures"
KEYS = {"hex", "callsign", "reg", "type", "desc", "operator", "lat", "lon", "alt_ft",
        "on_ground", "gs_kt", "track_deg", "vrate_fpm", "squawk", "emergency", "military",
        "category", "seen_s", "source", "alt_geom_ft", "sel_alt_ft", "ias_kt", "tas_kt", "mach",
        "wind_dir", "wind_kt", "oat_c", "pos_source", "year"}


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


def test_track_falls_back_to_calc_track():
    a = {"hex": "abc123", "lat": 50.0, "lon": 8.0, "alt_baro": 30000, "calc_track": 135}
    assert parse_adsbx({"ac": [a]}, "adsb.fi")[0]["track_deg"] == 135.0
    assert parse_adsbx({"ac": [dict(a, true_heading=90)]}, "adsb.fi")[0]["track_deg"] == 90.0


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


def test_extra_fields_from_live_fixture():
    a = next(x for x in parse_adsbx(load("adsbfi_area.json"), "x") if x["hex"] == "4b906c")
    assert (a["alt_ft"], a["alt_geom_ft"], a["sel_alt_ft"]) == (35000, 36050, 35008)
    assert (a["ias_kt"], a["tas_kt"], a["mach"]) == (264, 450, 0.78)
    assert (a["wind_dir"], a["wind_kt"], a["oat_c"]) == (290, 14, -54)
    assert a["pos_source"] == "ADS-B" and a["desc"] == "AIRBUS A-320"


def test_extra_fields_bad_values():
    a = parse_adsbx({"ac": [{"hex": "abc123", "lat": 1, "lon": 2, "alt_geom": "x", "ias": -5,
                             "mach": True, "wd": 999, "oat": "nan", "type": "mlat",
                             "nav_altitude_mcp": 1e9, "nav_altitude_fms": 12000,
                             "year": "19<b>"}]}, "x")[0]
    assert a["alt_geom_ft"] is a["ias_kt"] is a["mach"] is a["wind_dir"] is a["oat_c"] is None
    assert a["sel_alt_ft"] == 12000 and a["pos_source"] == "MLAT" and a["year"] is None
    b = parse_adsbx({"ac": [{"hex": "abc124", "lat": 1, "lon": 2, "type": "<svg>", "year": "2014"}]},
                    "x")[0]
    assert b["pos_source"] == "other" and b["year"] == "2014"


def test_opensky_conversion():
    now = 1000
    s = ["3c4a10", "DLH519  ", "Germany", 998, 999, 8.2, 50.05, 3345.18, False, 156.31,
         69.18, -0.33, None, 3535.68, "7700", False, 0, 4]
    a = parse_opensky({"time": now, "states": [s]})[0]
    assert a["alt_ft"] == 10975 and a["gs_kt"] == pytest.approx(303.8, abs=0.1)
    assert a["vrate_fpm"] == -65 and a["category"] == "A3" and a["emergency"]
    assert a["seen_s"] == 1 and a["callsign"] == "DLH519"
    assert a["alt_geom_ft"] == 11600 and a["pos_source"] == "ADS-B"
    ground = ["abc123", None, "X", 1, 1, 8.0, 50.0, None, True, 0, 250, None, None, None,
              None, False, 0]  # 17 fields: non-extended response
    g = parse_opensky({"time": 1, "states": [ground]})[0]
    assert g["on_ground"] and g["alt_ft"] is None and g["category"] is None
    nopos = ["abc124", "X", "X", 1, 1, None, None] + [None] * 11
    assert parse_opensky({"time": 1, "states": [nopos]}) == []
    assert parse_opensky({"time": 1, "states": None}) == []


# ------------------------------------------------------------------ backoff & limiter
def test_backoff():
    b = Backoff(cap_s=60)
    assert [b.fail(5) for _ in range(5)] == [10, 20, 40, 60, 60]
    b.success()
    assert not b.active and b.fail(5) == 10
    assert b.fail(5, retry_after=300) == 300  # server wish beats the cap


def test_backoff_until(monkeypatch):
    monkeypatch.setattr("squawk.backoff.time.monotonic", lambda: 1000.0)
    b = Backoff(cap_s=60)
    b.fail(5, retry_after=3600)
    assert b.until == 4600.0  # the poller waits for this, not for its next regular tick


def test_rate_limiter(monkeypatch):
    clock = [100.0]
    sleeps = []
    monkeypatch.setattr("squawk.sources.base.time.monotonic", lambda: clock[0])

    def fake_sleep(s):
        sleeps.append(s)
        clock[0] += s
    monkeypatch.setattr("squawk.sources.base.time.sleep", fake_sleep)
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


# ------------------------------------------------------------------ history + quota
from squawk.backoff import quota_interval  # noqa: E402
from squawk.sources.adsbx_v2 import parse_readsb_trace  # noqa: E402
from squawk.sources.base import Quota  # noqa: E402
from squawk.sources.opensky import parse_opensky_track  # noqa: E402


def test_readsb_trace_current_leg_only():
    raw = load("adsblol_trace_full.json")
    pts = parse_readsb_trace(raw)
    leg_start = next(i for i, r in enumerate(raw["trace"]) if r[6] & 2)
    assert 0 < len(pts) <= len(raw["trace"]) - leg_start
    # nothing from the previous leg (the leg's first row itself may be stale and dropped)
    assert pts[0][0] >= raw["timestamp"] + raw["trace"][leg_start][0] - 0.1
    assert all(a[0] <= b[0] for a, b in zip(pts, pts[1:]))  # oldest first
    assert all(p[3] is None or isinstance(p[3], int) for p in pts)


def test_readsb_trace_flags_and_ground():
    raw = {"timestamp": 1000.0, "trace": [
        [0, 1.0, 1.0, 5000, 200, 90, 0],
        [10, 2.0, 2.0, "ground", 10, 90, 2],   # new leg starts here
        [20, 3.0, 3.0, 1200, 150, 90, 1],     # stale -> dropped
        [30, 4.0, 4.0, 3000, 200, 90, 0],
        [40, None, 4.0, 3000, 200, 90, 0],    # no position -> dropped
    ]}
    assert parse_readsb_trace(raw) == [[1010.0, 2.0, 2.0, None], [1030.0, 4.0, 4.0, 3000]]
    assert parse_readsb_trace({"trace": []}) == []
    assert parse_readsb_trace(None) == []


def test_opensky_track():
    raw = load("opensky_track.json")
    pts = parse_opensky_track(raw)
    assert len(pts) == len(raw["path"])
    assert pts[0][0] == raw["path"][0][0]
    assert all(p[3] is None or p[3] >= 0 for p in pts)  # -304 m on the runway clamps to 0
    assert parse_opensky_track({"path": None}) == []


def test_quota_headers(monkeypatch):
    monkeypatch.setattr("squawk.sources.base.time.monotonic", lambda: 100.0)
    q = Quota()
    q.update({"x-ratelimit-limit": "500, 500;w=86400", "x-ratelimit-remaining": "452",
              "x-ratelimit-reset": "18318"})
    assert (q.limit, q.remaining, q.seconds_to_reset()) == (500, 452, 18318)
    o = Quota()
    o.update({"X-Rate-Limit-Remaining": "396"})  # OpenSky: credits, no reset time
    assert o.remaining == 396 and o.seconds_to_reset() is None
    n = Quota()
    n.update({})
    assert not n.known


def test_quota_interval():
    assert quota_interval(5, None, None) == 5  # no quota reported
    assert quota_interval(5, 396, None) == 5  # no reset time -> can't pace
    assert quota_interval(5, 452, 18318) == pytest.approx(18318 / 442)  # ~41 s
    assert quota_interval(5, 100_000, 3600) == 5  # plenty left
    assert quota_interval(5, 8, 600) == 600  # only the reserve left -> wait for reset


def test_mock_history():
    m = MockSource(count=20)
    pts = m.fetch_trace(m.tracks[5].base["hex"])
    assert len(pts) == 90 and all(a[0] < b[0] for a, b in zip(pts, pts[1:]))
    alts = [p[3] for p in pts]
    if m.tracks[5].base["alt_ft"]:  # climbs from the ground, then level
        assert alts[0] is None and alts[-1] == m.tracks[5].base["alt_ft"]
        assert all((x or 0) <= (y or 0) for x, y in zip(alts, alts[1:]))
    assert m.fetch_trace("000000") == []


# ------------------------------------------------------------------ routes
# Fixtures are hand-written in adsbdb's response shape with invented callsigns: adsbdb's route
# data may not be republished, so no recorded responses are kept in the repo.
from squawk.sources import routes as rt  # noqa: E402


def test_route_callsign_filter():
    for cs in ["DLH400", "BAW911U", "AUA42", "EWG1AB", " dlh9 "]:
        assert rt.is_route_callsign(cs), cs
    for cs in [None, "", "DINNA", "DABCD", "D-AIMA", "N123AB", "MAYDAY1", "DLH12345"]:
        assert not rt.is_route_callsign(cs), cs


def test_parse_adsbdb_route():
    r = rt.parse_adsbdb_route(load("adsbdb_route_example.json"))
    assert r["callsign"] == "TST123" and r["callsign_iata"] == "TS123"
    assert r["airline"] == {"name": "Test Air (fictional)", "icao": "TST", "iata": "TS"}
    assert r["origin"] == {"icao": "EDDF", "iata": "FRA", "name": "Frankfurt am Main Airport",
                           "city": "Frankfurt am Main", "country": "DE",
                           "lat": 50.0333, "lon": 8.5706}
    assert r["destination"]["iata"] == "JFK" and r["midpoint"] is None
    m = rt.parse_adsbdb_route(load("adsbdb_route_midpoint.json"))
    assert m["airline"] is None and m["midpoint"]["iata"] == "DXB"
    for bad in [load("adsbdb_route_unknown.json"), None, [], {"response": {"flightroute": {}}},
                {"response": {"flightroute": {"origin": {"latitude": "x"}, "destination": {}}}}]:
        assert rt.parse_adsbdb_route(bad) is None


def test_route_plausible():
    r = rt.parse_adsbdb_route(load("adsbdb_route_example.json"))  # FRA -> JFK
    assert rt.route_plausible(r, 50.03, 8.57)  # at the origin
    assert rt.route_plausible(r, 54.5, -25.0)  # mid-Atlantic, near the great circle
    assert rt.route_plausible(r, 40.7, -73.9)  # arriving
    assert rt.route_plausible(r, None, None)  # no position: nothing contradicts it
    assert not rt.route_plausible(r, 41.0, 28.0)  # Istanbul: far off the route
    assert not rt.route_plausible(r, 34.0, -118.0)  # Los Angeles: far beyond JFK
    m = rt.parse_adsbdb_route(load("adsbdb_route_midpoint.json"))  # LHR -> DXB -> SYD
    assert rt.route_plausible(m, 41.0, 28.0)  # first leg passes Istanbul
    assert rt.route_plausible(m, 5.0, 95.0)  # second leg over the Indian Ocean
    assert not rt.route_plausible(m, 40.6, -73.8)  # New York


class _Resp:
    """Minimal stand-in for a streamed requests.Response."""

    def __init__(self, status, body, headers=None):
        self.status_code, self.headers = status, headers or {}
        self._raw = body if isinstance(body, bytes) else json.dumps(body).encode()

    def iter_content(self, n):
        for i in range(0, len(self._raw), n):
            yield self._raw[i:i + n]

    def close(self):
        pass


def test_route_lookup_http(monkeypatch):
    calls = []

    def fake(status, body):
        def request(method, url, **kw):
            calls.append(url)
            return _Resp(status, body)
        monkeypatch.setattr(rt.http_request.__globals__["_session"](), "request", request)

    lookup = rt.RouteLookup(RateLimiter(0))
    fake(200, load("adsbdb_route_example.json"))
    assert lookup.fetch("tst123")["destination"]["iata"] == "JFK"
    assert calls[-1] == "https://api.adsbdb.com/v0/callsign/TST123"
    fake(404, load("adsbdb_route_unknown.json"))
    assert lookup.fetch("TST124") is None  # unknown is a normal result, not an error
    n = len(calls)
    assert lookup.fetch("DINNA") is None and len(calls) == n  # not looked up at all
    fake(500, {})
    with pytest.raises(SourceError):
        lookup.fetch("TST125")


def test_mock_routes():
    m = rt.MockRoutes()
    r = m.fetch("DLH400")
    assert r and "FRA" in (r["origin"]["iata"], r["destination"]["iata"])
    assert m.fetch("DLH400") == r  # deterministic
    assert m.fetch("DINNA") is None
    assert sum(m.fetch(f"DLH{i}") is None for i in range(1, 200)) in range(10, 60)


def test_readsb_trace_merge_recent():
    from squawk.sources.adsbx_v2 import merge_readsb_traces
    full = {"timestamp": 1000.0, "trace": [[0, 1.0, 1.0, 3000, 0, 0, 2], [10, 2.0, 2.0, 4000]]}
    # recent overlaps full at t=1010, then adds two newer rows
    recent = {"timestamp": 1005.0, "trace": [[5, 2.0, 2.0, 4000], [15, 3.0, 3.0, 5000],
                                             ["25", 4.0, 4.0, 6000]]}
    merged = merge_readsb_traces(full, recent)
    assert [r[0] for r in merged["trace"]] == [1000.0, 1010.0, 1020.0, 1030.0]
    assert parse_readsb_trace(merged)[-1] == [1030.0, 4.0, 4.0, 6000]
    # a new leg inside recent drops everything before it
    recent["trace"][1] = [15, 3.0, 3.0, 5000, 0, 0, 2]
    assert [p[0] for p in parse_readsb_trace(merge_readsb_traces(full, recent))] == [1020.0, 1030.0]
    # a failed recent request leaves the full trace as it was
    assert parse_readsb_trace(merge_readsb_traces(full, None)) == parse_readsb_trace(full)


def test_adsblol_trace_fetches_recent_and_survives_its_failure(monkeypatch):
    from squawk.sources import adsbx_v2
    full = {"timestamp": 1000.0, "trace": [[0, 1.0, 1.0, 3000], [10, 2.0, 2.0, 4000]]}
    recent = {"timestamp": 1000.0, "trace": [[10, 2.0, 2.0, 4000], [20, 3.0, 3.0, 5000]]}
    urls, recent_fails = [], [False]

    def fake(method, url, *a, **kw):
        urls.append(url)
        if url.endswith("/full/abc123"):
            return full
        if recent_fails[0]:
            raise SourceError("adsb.lol history: rate limited (HTTP 429)")
        return recent
    monkeypatch.setattr(adsbx_v2, "http_request", fake)
    tr = adsbx_v2.ADSBLolTrace(limiter=RateLimiter(0))
    assert [p[0] for p in tr.fetch("abc123")] == [1000.0, 1010.0, 1020.0]
    assert urls == ["https://api.adsb.lol/1/trace/full/abc123",
                    "https://api.adsb.lol/1/trace/recent/abc123"]
    recent_fails[0] = True
    assert [p[0] for p in tr.fetch("abc123")] == [1000.0, 1010.0]
