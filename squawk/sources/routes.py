# SPDX-License-Identifier: GPL-3.0-only
"""Flight routes (origin → destination) by callsign.

ADS-B carries no flight plan, so the route comes from adsbdb.com, which knows the *usual* route
of a callsign. It can be wrong (callsigns get reused), so ``route_plausible`` checks it against
the aircraft's position. The route data belongs to its authors (see README); Squawk only shows
live lookups and keeps them in memory, it never stores or republishes them.
"""
from __future__ import annotations

import math
import re
import zlib
from urllib.parse import quote

from squawk.sources.base import RateLimiter, clean_str, distance_nm, http_request

ADSBDB_URL = "https://api.adsbdb.com/v0/callsign/{cs}"
EARTH_NM = 3440.065

# Airline-style ICAO callsigns: 3-letter operator + flight number (+ optional suffix letters).
# Registrations (DABCD, N123AB) and private/military names (DINNA, GAF123?) are not looked up.
_CALLSIGN_RE = re.compile(r"^[A-Z]{3}[0-9][A-Z0-9]{0,3}$")


def is_route_callsign(cs: str | None) -> bool:
    return bool(cs) and bool(_CALLSIGN_RE.match(cs.strip().upper()))


def _s(v, n: int = 100):
    return clean_str(v, n) if isinstance(v, str) else None


def _airport(a) -> dict | None:
    if not isinstance(a, dict):
        return None
    try:
        lat, lon = float(a["latitude"]), float(a["longitude"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return {"icao": _s(a.get("icao_code"), 4), "iata": _s(a.get("iata_code"), 3),
            "name": _s(a.get("name")), "city": _s(a.get("municipality")),
            "country": _s(a.get("country_iso_name"), 2), "lat": lat, "lon": lon}


def parse_adsbdb_route(data) -> dict | None:
    """adsbdb /v0/callsign response -> normalized route, or None if it has no usable route."""
    try:
        fr = data["response"]["flightroute"]
    except (KeyError, TypeError):
        return None
    if not isinstance(fr, dict):
        return None
    origin, dest = _airport(fr.get("origin")), _airport(fr.get("destination"))
    if not origin or not dest:
        return None
    al = fr.get("airline") if isinstance(fr.get("airline"), dict) else {}
    airline = {"name": _s(al.get("name")), "icao": _s(al.get("icao"), 4), "iata": _s(al.get("iata"), 3)}
    return {
        "callsign": _s(fr.get("callsign"), 8),
        "callsign_iata": _s(fr.get("callsign_iata"), 8),
        "airline": airline if airline["name"] else None,
        "origin": origin,
        "midpoint": _airport(fr.get("midpoint")),
        "destination": dest,
    }


# ------------------------------------------------------------------ plausibility
def _bearing(lat1, lon1, lat2, lon2) -> float:
    p1, p2, dl = math.radians(lat1), math.radians(lat2), math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return math.atan2(y, x)


def _leg_ok(a: dict, b: dict, lat: float, lon: float) -> bool:
    """Is (lat, lon) near the great circle a→b and not far beyond either end?"""
    length = distance_nm(a["lat"], a["lon"], b["lat"], b["lon"])
    margin = max(150.0, 0.2 * length)
    d13 = distance_nm(a["lat"], a["lon"], lat, lon)
    if d13 <= margin:  # near the start (also covers a == b)
        return True
    dtheta = _bearing(a["lat"], a["lon"], lat, lon) - _bearing(a["lat"], a["lon"], b["lat"], b["lon"])
    ang = d13 / EARTH_NM
    xt = math.asin(max(-1.0, min(1.0, math.sin(ang) * math.sin(dtheta)))) * EARTH_NM
    cos_xt = math.cos(xt / EARTH_NM)
    at = math.acos(max(-1.0, min(1.0, math.cos(ang) / cos_xt))) * EARTH_NM if cos_xt else 0.0
    if math.cos(dtheta) < 0:
        at = -at
    return abs(xt) <= margin and -margin <= at <= length + margin


def route_plausible(route: dict, lat: float | None, lon: float | None) -> bool:
    """True if the aircraft position fits the route (any leg, if it has a midpoint).
    Unknown position counts as plausible: there is nothing to contradict the route."""
    if lat is None or lon is None:
        return True
    pts = [route["origin"]] + ([route["midpoint"]] if route.get("midpoint") else []) + [route["destination"]]
    return any(_leg_ok(pts[i], pts[i + 1], lat, lon) for i in range(len(pts) - 1))


# ------------------------------------------------------------------ lookups
class RouteLookup:
    """Live route lookups from adsbdb.com, one request per (uncached) selection."""

    name = "adsbdb.com"

    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or RateLimiter(1.0)

    def fetch(self, callsign: str) -> dict | None:
        """Route for the callsign, None if unknown. Raises SourceError on failure."""
        if not is_route_callsign(callsign):
            return None
        cs = quote(callsign.strip().upper(), safe="")
        data = http_request("GET", ADSBDB_URL.format(cs=cs), "Route lookup", self.limiter,
                            none_on=(404,))
        return parse_adsbdb_route(data) if data is not None else None


# Real airports (public facts) for offline simulated routes.
_MOCK_AIRPORTS = [
    ("EDDF", "FRA", "Frankfurt am Main Airport", "Frankfurt am Main", "DE", 50.0333, 8.5706),
    ("EGLL", "LHR", "London Heathrow Airport", "London", "GB", 51.4706, -0.4619),
    ("LFPG", "CDG", "Charles de Gaulle International Airport", "Paris", "FR", 49.0128, 2.55),
    ("EHAM", "AMS", "Amsterdam Airport Schiphol", "Amsterdam", "NL", 52.3086, 4.7639),
    ("LEMD", "MAD", "Adolfo Suárez Madrid–Barajas Airport", "Madrid", "ES", 40.4719, -3.5626),
    ("LOWW", "VIE", "Vienna International Airport", "Vienna", "AT", 48.1103, 16.5697),
    ("LSZH", "ZRH", "Zürich Airport", "Zurich", "CH", 47.4647, 8.5492),
    ("EDDM", "MUC", "Munich Airport", "Munich", "DE", 48.3538, 11.7861),
    ("LTFM", "IST", "Istanbul Airport", "Istanbul", "TR", 41.2753, 28.7519),
    ("OMDB", "DXB", "Dubai International Airport", "Dubai", "AE", 25.2528, 55.3644),
    ("KJFK", "JFK", "John F. Kennedy International Airport", "New York", "US", 40.6398, -73.7789),
]


def _mock_airport(row) -> dict:
    icao, iata, name, city, country, lat, lon = row
    return {"icao": icao, "iata": iata, "name": name, "city": city, "country": country,
            "lat": lat, "lon": lon}


class MockRoutes:
    """Deterministic routes to/from Frankfurt for simulated traffic. About one in seven
    callsigns has no route, so the "unknown" state shows up too."""

    name = "mock routes"

    def fetch(self, callsign: str) -> dict | None:
        if not is_route_callsign(callsign):
            return None
        cs = callsign.strip().upper()
        h = zlib.crc32(cs.encode())
        if h % 7 == 0:
            return None
        fra, other = _MOCK_AIRPORTS[0], _MOCK_AIRPORTS[1 + h % (len(_MOCK_AIRPORTS) - 1)]
        a, b = (fra, other) if h & 1 else (other, fra)
        return {"callsign": cs, "callsign_iata": None,
                "airline": {"name": f"{cs[:3]} (simulated)", "icao": cs[:3], "iata": None},
                "origin": _mock_airport(a), "midpoint": None, "destination": _mock_airport(b)}
