# SPDX-License-Identifier: GPL-3.0-only
"""OpenSky Network REST source (anonymous or OAuth2 client credentials)."""
from __future__ import annotations

import math
import threading
import time

from squawk.sources.base import (EMERGENCY_SQUAWKS, no_extras, MAX_RADIUS_NM, Quota, RateLimiter,
                                   Source, SourceError, clean_str, http_request)

API = "https://opensky-network.org/api"
TOKEN_URL = ("https://auth.opensky-network.org/auth/realms/opensky-network"
             "/protocol/openid-connect/token")

M_TO_FT = 3.280839895
MS_TO_KT = 1.943844492
MS_TO_FPM = 196.8503937

# OpenSky position_source (index 16)
POS_SOURCES = {0: "ADS-B", 1: "ASTERIX", 2: "MLAT", 3: "FLARM"}

# OpenSky extended category index -> ADS-B emitter category
CATEGORY = {2: "A1", 3: "A2", 4: "A3", 5: "A4", 6: "A5", 7: "A6", 8: "A7",
            9: "B1", 10: "B2", 11: "B3", 12: "B4", 14: "B6", 15: "B7",
            16: "C1", 17: "C2", 18: "C3", 19: "C4", 20: "C5"}


def _get(s, i):
    return s[i] if len(s) > i else None


def normalize_state(s: list, now: float | None) -> dict | None:
    if not isinstance(s, list) or len(s) < 17:
        return None
    lon, lat = _get(s, 5), _get(s, 6)
    hex_ = clean_str(s[0], 7)
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)) or not hex_ \
            or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    alt_m = s[7] if s[7] is not None else _get(s, 13)
    on_ground = bool(s[8])
    geo_m = _get(s, 13)
    geo_m = geo_m if isinstance(geo_m, (int, float)) and not isinstance(geo_m, bool) else None
    vel, vr = s[9], s[11]
    squawk = clean_str(_get(s, 14), 4)
    last = s[4] or s[3]
    seen = max(0.0, float(now - last)) if (now and last) else 0.0
    return {
        "hex": hex_.lower(),
        "callsign": clean_str(s[1], 8),
        "reg": None, "type": None, "desc": None, "operator": None,
        "lat": float(lat), "lon": float(lon),
        "alt_ft": None if (on_ground or alt_m is None) else int(round(alt_m * M_TO_FT)),
        "on_ground": on_ground,
        "gs_kt": None if vel is None else round(vel * MS_TO_KT, 1),
        "track_deg": s[10],
        "vrate_fpm": None if vr is None else int(round(vr * MS_TO_FPM)),
        "squawk": squawk, "emergency": squawk in EMERGENCY_SQUAWKS,
        "military": False,
        "category": CATEGORY.get(_get(s, 17)),
        "seen_s": seen, "source": "opensky",
        **no_extras(),
        "alt_geom_ft": None if (on_ground or geo_m is None) else int(round(geo_m * M_TO_FT)),
        "pos_source": POS_SOURCES.get(_get(s, 16)),
    }


def parse_opensky(data) -> list[dict]:
    if not isinstance(data, dict):
        return []
    now = data.get("time")
    out = []
    for s in data.get("states") or []:
        n = normalize_state(s, now)
        if n:
            out.append(n)
    return out


def parse_opensky_track(data) -> list[list]:
    """/tracks/all -> [[unix_time, lat, lon, alt_ft|None], ...].
    Path rows are [time, lat, lon, baro_altitude_m, true_track, on_ground]."""
    if not isinstance(data, dict):
        return []
    out = []
    for r in data.get("path") or []:
        if not isinstance(r, list) or len(r) < 3 or r[1] is None or r[2] is None:
            continue
        on_ground = len(r) > 5 and bool(r[5])
        alt = r[3] if len(r) > 3 else None
        out.append([float(r[0]), float(r[1]), float(r[2]),
                    None if (on_ground or alt is None) else max(0, int(round(alt * M_TO_FT)))])
    return out


def clamp_bbox(lat, lon, radius_nm, bbox):
    """Intersect the view bbox with the square around the (capped) query circle."""
    r = min(radius_nm, MAX_RADIUS_NM)
    dlat = r / 60.0
    dlon = r / (60.0 * max(0.05, math.cos(math.radians(lat))))
    cw, ce = lon - dlon, lon + dlon
    if cw < -180 or ce > 180:  # circle crosses the date line: don't cut the box at it
        cw, ce = -180, 180
    s, w, n, e = bbox
    return (max(s, lat - dlat, -90), max(w, cw, -180),
            min(n, lat + dlat, 90), min(e, ce, 180))


class TokenManager:
    """OAuth2 client-credentials token, refreshed a minute before it expires."""

    def __init__(self, client_id: str, client_secret: str):
        self.client_id, self.client_secret = client_id, client_secret
        self._token: str | None = None
        self._expires = 0.0
        self._lock = threading.Lock()

    def token(self) -> str:
        with self._lock:
            if self._token and time.monotonic() < self._expires - 60:
                return self._token
            data = http_request("POST", TOKEN_URL, "OpenSky auth", data={
                "grant_type": "client_credentials",
                "client_id": self.client_id, "client_secret": self.client_secret})
            tok = data.get("access_token") if isinstance(data, dict) else None
            if not tok:
                raise SourceError("OpenSky auth: no access token in response")
            self._token = tok
            self._expires = time.monotonic() + float(data.get("expires_in", 1800))
            return tok


class OpenSkySource(Source):
    key = "opensky"
    name = "OpenSky"

    def __init__(self, client_id: str = "", client_secret: str = ""):
        self.auth = TokenManager(client_id, client_secret) if client_id and client_secret else None
        if self.auth:
            self.min_interval, self.min_spacing = 5.0, 5.0
            self.notice = "OpenSky (registered): 4,000 credits/day."
        else:
            self.min_interval, self.min_spacing = 30.0, 10.0
            self.notice = ("OpenSky anonymous: 400 credits/day and 10 s resolution — "
                           "the daily quota runs out after a few hours of polling.")
        self.limiter = RateLimiter(self.min_spacing)
        self.quota = Quota()  # OpenSky reports remaining credits, but no reset time
        self._last: list[dict] = []

    def _get(self, params, path="/states/all") -> dict:
        headers = {}
        if self.auth:
            headers["Authorization"] = f"Bearer {self.auth.token()}"
        return http_request("GET", f"{API}{path}", self.name, self.limiter, self.quota,
                            params=params, headers=headers)

    def fetch_trace(self, hex_):
        try:
            data = self._get({"icao24": hex_.lstrip("~"), "time": 0}, path="/tracks/all")
        except SourceError as e:
            if "HTTP 404" in e.message:
                return []  # no track for this aircraft
            raise
        return parse_opensky_track(data)

    def fetch_area(self, lat, lon, radius_nm, bbox):
        s, w, n, e = clamp_bbox(lat, lon, radius_nm, bbox)
        params = {"lamin": f"{s:.4f}", "lomin": f"{w:.4f}", "lamax": f"{n:.4f}",
                  "lomax": f"{e:.4f}", "extended": 1}
        self._last = parse_opensky(self._get(params))
        return self._last

    def lookup_one(self, kind, value):
        if kind == "hex":
            return parse_opensky(self._get({"icao24": value.lstrip("~"), "extended": 1}))
        if kind == "callsign":  # OpenSky has no callsign query; search the last area result
            return [a for a in self._last if (a["callsign"] or "").upper() == value]
        return []  # OpenSky state vectors carry no registration
