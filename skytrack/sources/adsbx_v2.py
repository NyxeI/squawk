# SPDX-License-Identifier: GPL-3.0-only
"""ADSBx-v2-compatible sources: adsb.lol, airplanes.live, adsb.fi."""
from __future__ import annotations

import math
from dataclasses import dataclass
from urllib.parse import quote

from skytrack.sources.base import (EMERGENCY_SQUAWKS, MAX_RADIUS_NM, RateLimiter,
                                   Source, http_request)


def _num(v, cast=float):
    if v is None or isinstance(v, bool):
        return None
    try:
        return cast(v)
    except (TypeError, ValueError):
        return None


def normalize_adsbx(a: dict, source: str) -> dict | None:
    lat, lon = _num(a.get("lat")), _num(a.get("lon"))
    if lat is None or lon is None or not a.get("hex"):
        return None
    alt = a.get("alt_baro")
    on_ground = alt == "ground"
    alt_ft = None if on_ground else _num(alt, lambda x: int(round(float(x))))
    if alt_ft is None and not on_ground:
        alt_ft = _num(a.get("alt_geom"), lambda x: int(round(float(x))))
    track = _num(a.get("track"))
    if track is None:
        track = _num(a.get("true_heading"))
    if track is None:
        track = _num(a.get("mag_heading"))
    vrate = _num(a.get("baro_rate"), int)
    if vrate is None:
        vrate = _num(a.get("geom_rate"), int)
    squawk = a.get("squawk") or None
    em = a.get("emergency")
    emergency = squawk in EMERGENCY_SQUAWKS or (em not in (None, "", "none"))
    seen = _num(a.get("seen_pos"))
    if seen is None:
        seen = _num(a.get("seen")) or 0.0
    return {
        "hex": str(a["hex"]).strip().lower(),
        "callsign": (a.get("flight") or "").strip() or None,
        "reg": (a.get("r") or "").strip() or None,
        "type": (a.get("t") or "").strip() or None,
        "desc": (a.get("desc") or "").strip() or None,
        "operator": (a.get("ownOp") or "").strip() or None,
        "lat": lat, "lon": lon,
        "alt_ft": alt_ft, "on_ground": on_ground,
        "gs_kt": _num(a.get("gs")), "track_deg": track, "vrate_fpm": vrate,
        "squawk": squawk, "emergency": bool(emergency),
        "military": bool((_num(a.get("dbFlags"), int) or 0) & 1),
        "category": a.get("category") or None,
        "seen_s": seen, "source": source,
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


ADSB_LOL = ADSBXConfig("adsb.lol", "adsb.lol", "https://api.adsb.lol",
                       "/v2/lat/{lat}/lon/{lon}/dist/{nm}", "/v2/hex/{q}",
                       "/v2/callsign/{q}", "/v2/reg/{q}", 1.0)
AIRPLANES_LIVE = ADSBXConfig(
    "airplanes.live", "airplanes.live", "https://api.airplanes.live/v2",
    "/point/{lat}/{lon}/{nm}", "/hex/{q}", "/callsign/{q}", "/reg/{q}", 1.0,
    notice="airplanes.live: non-commercial use only, 1 request/s. "
           "The API may refuse unregistered projects (HTTP 403).")
ADSB_FI = ADSBXConfig("adsb.fi", "adsb.fi", "https://opendata.adsb.fi/api",
                      "/v2/lat/{lat}/lon/{lon}/dist/{nm}", "/v2/hex/{q}",
                      "/v2/callsign/{q}", "/v2/registration/{q}", 1.0)


class ADSBXSource(Source):
    min_interval = 2.0

    def __init__(self, cfg: ADSBXConfig):
        self.cfg = cfg
        self.key, self.name, self.notice = cfg.key, cfg.name, cfg.notice
        self.min_spacing = cfg.spacing_s
        self.limiter = RateLimiter(cfg.spacing_s)

    def area_url(self, lat, lon, radius_nm) -> str:
        nm = max(1, min(MAX_RADIUS_NM, math.ceil(radius_nm)))
        return self.cfg.base + self.cfg.area.format(lat=f"{lat:.4f}", lon=f"{lon:.4f}", nm=nm)

    def fetch_area(self, lat, lon, radius_nm, bbox):
        data = http_request("GET", self.area_url(lat, lon, radius_nm), self.name, self.limiter)
        return parse_adsbx(data, self.key)

    def lookup_one(self, kind, value):
        tpl = getattr(self.cfg, kind)
        url = self.cfg.base + tpl.format(q=quote(value, safe=""))
        return parse_adsbx(http_request("GET", url, self.name, self.limiter), self.key)
