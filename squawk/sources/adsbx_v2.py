# SPDX-License-Identifier: GPL-3.0-only
"""ADSBx-v2-compatible sources: adsb.lol, airplanes.live, adsb.fi."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from urllib.parse import quote

from squawk.sources.base import (EMERGENCY_SQUAWKS, MAX_RADIUS_NM, Quota, RateLimiter,
                                   Source, SourceError, clean_str, http_request)


def _num(v, cast=float):
    if v is None or isinstance(v, bool):
        return None
    try:
        r = cast(v)
    except (TypeError, ValueError, OverflowError):
        return None
    return r if not isinstance(r, float) or math.isfinite(r) else None


# readsb "type": where the position came from
POS_SOURCES = {"adsb_icao": "ADS-B", "adsb_icao_nt": "ADS-B", "adsr_icao": "ADS-R",
               "tisb_icao": "TIS-B", "tisb_trackfile": "TIS-B", "tisb_other": "TIS-B",
               "adsb_other": "ADS-B", "adsr_other": "ADS-R", "adsc": "ADS-C", "mlat": "MLAT",
               "mode_s": "Mode S", "other": "other", "unknown": None}


def _int(x):
    return int(round(float(x)))


def normalize_adsbx(a: dict, source: str) -> dict | None:
    lat, lon = _num(a.get("lat")), _num(a.get("lon"))
    hex_ = clean_str(a.get("hex"), 7)
    if lat is None or lon is None or not hex_ or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    alt = a.get("alt_baro")
    on_ground = alt == "ground"
    alt_ft = None if on_ground else _num(alt, _int)
    if alt_ft is None and not on_ground:
        alt_ft = _num(a.get("alt_geom"), _int)
    track = _num(a.get("track"))
    if track is None:
        track = _num(a.get("true_heading"))
    if track is None:
        track = _num(a.get("mag_heading"))
    if track is None:  # readsb's own estimate from successive positions
        track = _num(a.get("calc_track"))
    vrate = _num(a.get("baro_rate"), int)
    if vrate is None:
        vrate = _num(a.get("geom_rate"), int)
    squawk = clean_str(a.get("squawk"), 4)
    em = a.get("emergency")
    emergency = squawk in EMERGENCY_SQUAWKS or (em not in (None, "", "none"))
    seen = _num(a.get("seen_pos"))
    if seen is None:
        seen = _num(a.get("seen")) or 0.0
    return {
        "hex": hex_.lower(),
        "callsign": clean_str(a.get("flight"), 8),
        "reg": clean_str(a.get("r"), 12),
        "type": clean_str(a.get("t"), 8),
        "desc": clean_str(a.get("desc"), 100),
        "operator": clean_str(a.get("ownOp"), 100),
        "lat": lat, "lon": lon,
        "alt_ft": alt_ft, "on_ground": on_ground,
        "gs_kt": _num(a.get("gs")), "track_deg": track, "vrate_fpm": vrate,
        "squawk": squawk, "emergency": bool(emergency),
        "military": bool((_num(a.get("dbFlags"), int) or 0) & 1),
        "category": clean_str(a.get("category"), 2),
        "seen_s": seen, "source": source,
        **extra_fields(a),
    }


def _bounded(v, lo, hi, cast=float):
    n = _num(v, cast)
    return n if n is not None and lo <= n <= hi else None


def extra_fields(a: dict) -> dict:
    """Optional details for the panel. Absent or out-of-range values become None."""
    year = clean_str(a.get("year"), 4)
    sel = _bounded(a.get("nav_altitude_mcp"), -2000, 70000, _int)
    if sel is None:
        sel = _bounded(a.get("nav_altitude_fms"), -2000, 70000, _int)
    pos = a.get("type")
    return {
        "alt_geom_ft": _bounded(a.get("alt_geom"), -2000, 150000, _int),
        "sel_alt_ft": sel,
        "ias_kt": _bounded(a.get("ias"), 0, 1500),
        "tas_kt": _bounded(a.get("tas"), 0, 3000),
        "mach": _bounded(a.get("mach"), 0, 5),
        "wind_dir": _bounded(a.get("wd"), 0, 360),
        "wind_kt": _bounded(a.get("ws"), 0, 400),
        "oat_c": _bounded(a.get("oat"), -100, 60),
        "pos_source": POS_SOURCES.get(pos, "other") if isinstance(pos, str) else None,
        "year": year if year and year.isdigit() else None,
    }


def parse_adsbx(data, source: str) -> list[dict]:
    if not isinstance(data, dict):
        return []
    if "hex" in data:  # single-aircraft response
        items = [data]
    else:
        items = data.get("ac")
        if items is None:
            items = data.get("aircraft")
    out = []
    for a in items or []:
        if isinstance(a, dict):
            n = normalize_adsbx(a, source)
            if n:
                out.append(n)
    return out


def parse_readsb_trace(data) -> list[list]:
    """readsb trace JSON -> current flight leg as [[unix_time, lat, lon, alt_ft|None], ...].

    Trace rows are [secs_after_timestamp, lat, lon, alt|"ground", gs, track, flags, ...];
    flags bit 1 = stale position, bit 2 = start of a new leg (flight)."""
    if not isinstance(data, dict) or not isinstance(data.get("trace"), list):
        return []
    t0 = _num(data.get("timestamp"))
    if t0 is None:
        return []
    rows = [r for r in data["trace"] if isinstance(r, list) and len(r) >= 4]

    def flags(r):
        return r[6] if len(r) > 6 and isinstance(r[6], int) else 0
    start = max((i for i, r in enumerate(rows) if flags(r) & 2), default=0)
    out = []
    for r in rows[start:]:
        lat, lon, off = _num(r[1]), _num(r[2]), _num(r[0])
        if lat is None or lon is None or off is None or flags(r) & 1:
            continue
        alt = None if r[3] == "ground" else _num(r[3], lambda x: int(round(float(x))))
        out.append([round(t0 + off, 1), lat, lon, alt])
    return out


def merge_readsb_traces(full, recent):
    """Append the rows of a recent trace that are newer than the full trace's last row.
    Offsets become absolute times, so the result has timestamp 0."""
    def rows(d):
        if not isinstance(d, dict) or not isinstance(d.get("trace"), list):
            return []
        t0 = _num(d.get("timestamp"))
        if t0 is None:
            return []
        return [[t0 + off, *r[1:]] for r in d["trace"]
                if isinstance(r, list) and len(r) >= 4 and (off := _num(r[0])) is not None]
    out = rows(full)
    last = out[-1][0] if out else float("-inf")
    out += [r for r in rows(recent) if r[0] > last]
    return {"timestamp": 0, "trace": out}


class ADSBLolTrace:
    """Flight history from adsb.lol (/1/trace/full + /recent). Each fetch costs two metered requests."""

    URL = "https://api.adsb.lol/1/trace/{kind}/{hex}"

    def __init__(self, api_key: str = "", limiter: RateLimiter | None = None,
                 quota: Quota | None = None):
        self.api_key = api_key
        self.limiter = limiter or RateLimiter(1.0)
        self.quota = quota or Quota()

    def fetch(self, hex_: str) -> list[list]:
        if not HEX_ONLY.match(hex_):
            return []  # non-ICAO (~) addresses have no trace
        headers = {"x-api-key": self.api_key} if self.api_key else {}
        get = lambda kind: http_request("GET", self.URL.format(kind=kind, hex=hex_),  # noqa: E731
                                        "adsb.lol history", self.limiter, self.quota, headers=headers)
        full = get("full")
        # readsb rewrites trace_full only every ~15 min; trace_recent covers the last ~20 min
        try:
            recent = get("recent")
        except SourceError:
            recent = None
        return parse_readsb_trace(merge_readsb_traces(full, recent))


HEX_ONLY = re.compile(r"^[0-9a-f]{6}$")


@dataclass(frozen=True)
class ADSBXConfig:
    key: str
    name: str
    base: str
    area: str
    hex: str
    callsign: str
    reg: str
    spacing_s: float  # min gap between any two requests
    notice: str = ""


ADSB_LOL = ADSBXConfig(
    "adsb.lol", "adsb.lol", "https://api.adsb.lol",
    "/v2/lat/{lat}/lon/{lon}/dist/{nm}", "/v2/hex/{q}", "/v2/callsign/{q}", "/v2/reg/{q}", 1.0,
    notice="adsb.lol: 500 requests/day per IP without an API key — Squawk slows the refresh "
           "to make the quota last. A free key (Settings…) raises it to 1,000–7,200/day.")
AIRPLANES_LIVE = ADSBXConfig(
    "airplanes.live", "airplanes.live", "https://api.airplanes.live/v2",
    "/point/{lat}/{lon}/{nm}", "/hex/{q}", "/callsign/{q}", "/reg/{q}", 1.0,
    notice="airplanes.live: non-commercial use only, 1 request/s. "
           "The API may refuse unregistered projects (HTTP 403).")
ADSB_FI = ADSBXConfig("adsb.fi", "adsb.fi", "https://opendata.adsb.fi/api",
                      "/v2/lat/{lat}/lon/{lon}/dist/{nm}", "/v2/hex/{q}",
                      "/v2/callsign/{q}", "/v2/registration/{q}", 1.0,
                      notice="adsb.fi: free open data, 1 request/s, non-commercial use.")


class ADSBXSource(Source):
    min_interval = 2.0

    def __init__(self, cfg: ADSBXConfig, api_key: str = "", trace: ADSBLolTrace | None = None):
        """api_key is sent as x-api-key (adsb.lol only). History always comes from adsb.lol,
        the only one of the three with a public trace API."""
        self.cfg = cfg
        self.key, self.name, self.notice = cfg.key, cfg.name, cfg.notice
        self.min_spacing = cfg.spacing_s
        self.trace = trace or ADSBLolTrace(api_key)
        if cfg is ADSB_LOL:  # same server and budget as the history client: share both
            self.limiter, self.quota = self.trace.limiter, self.trace.quota
        else:
            self.limiter, self.quota = RateLimiter(cfg.spacing_s), Quota()
        self.headers = {"x-api-key": api_key} if (api_key and cfg is ADSB_LOL) else {}

    def area_url(self, lat, lon, radius_nm) -> str:
        nm = max(1, min(MAX_RADIUS_NM, math.ceil(radius_nm)))
        return self.cfg.base + self.cfg.area.format(lat=f"{lat:.4f}", lon=f"{lon:.4f}", nm=nm)

    def _get(self, url):
        return http_request("GET", url, self.name, self.limiter, self.quota, headers=self.headers)

    def fetch_area(self, lat, lon, radius_nm, bbox):
        return parse_adsbx(self._get(self.area_url(lat, lon, radius_nm)), self.key)

    def lookup_one(self, kind, value):
        tpl = getattr(self.cfg, kind)
        return parse_adsbx(self._get(self.cfg.base + tpl.format(q=quote(value, safe=""))), self.key)

    def fetch_trace(self, hex_):
        return self.trace.fetch(hex_)
