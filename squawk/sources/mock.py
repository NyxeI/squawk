# SPDX-License-Identifier: GPL-3.0-only
"""Offline source: replays fixture aircraft and synthetic traffic moving on smooth orbits."""
from __future__ import annotations

import json
import math
import random
import time
from pathlib import Path

from squawk.sources.adsbx_v2 import parse_adsbx
from squawk.sources.base import EMERGENCY_SQUAWKS, Source, no_extras, SourceError, distance_nm

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"
CENTER = (50.0379, 8.5622)  # Frankfurt airport
NM_PER_DEG = 60.0


def _offset(lat, lon, north_nm, east_nm):
    return (lat + north_nm / NM_PER_DEG,
            lon + east_nm / (NM_PER_DEG * max(0.05, math.cos(math.radians(lat)))))


class _Track:
    """An aircraft flying a circle of radius r around a centre, tangent to its track."""

    def __init__(self, base: dict, rng: random.Random):
        self.base = base
        gs = base.get("gs_kt") or 0.0
        if base["on_ground"]:
            gs = min(gs, 15.0)
        self.gs = gs
        self.dir = rng.choice((1, -1))
        self.r = 0.3 if base["on_ground"] else rng.uniform(40, 160)
        track = base.get("track_deg") or 0.0
        self.angle0 = math.radians(track - 90 * self.dir)
        self.c = _offset(base["lat"], base["lon"],
                         -self.r * math.cos(self.angle0), -self.r * math.sin(self.angle0))

    def at(self, t: float) -> dict:
        ang = self.angle0 + self.dir * (self.gs * t / 3600.0) / self.r
        lat, lon = _offset(self.c[0], self.c[1], self.r * math.cos(ang), self.r * math.sin(ang))
        a = dict(self.base)
        a["lat"], a["lon"] = round(lat, 6), round(lon, 6)
        a["seen_s"] = 0.0  # positions are computed live, so always fresh
        if self.gs > 0:
            a["track_deg"] = round((math.degrees(ang) + 90 * self.dir) % 360, 1)
        return a


CATS = ["A1"] * 2 + ["A2"] + ["A3"] * 8 + ["A5"] * 3 + ["A7"] + [None]
AIRLINES = ["DLH", "CFG", "EWG", "RYR", "BAW", "AFR", "KLM", "UAE", "SWR", "AUA", "THY", "WZZ"]


def _synthetic(n: int, rng: random.Random) -> list[dict]:
    out = []
    for i in range(n):
        cat = rng.choice(CATS)
        ground = rng.random() < 0.04
        if ground:
            cat = rng.choice(["C1", "C2", "A3"])
        d, b = rng.uniform(0, 240) ** 0.5 * 240 ** 0.5, rng.uniform(0, 2 * math.pi)
        lat, lon = _offset(*CENTER, d * math.cos(b), d * math.sin(b))
        light = cat in ("A1", "A2", "A7")
        alt = None if ground else (rng.randint(5, 80) * 100 if light else rng.randint(20, 410) * 100)
        squawk = f"{rng.randint(0, 7777):04d}".replace("8", "1").replace("9", "2")
        if squawk in EMERGENCY_SQUAWKS:
            squawk = "1000"
        out.append({
            "hex": f"{0x3c8000 + i:06x}",
            "callsign": None if ground and cat.startswith("C") else
            f"{rng.choice(AIRLINES)}{rng.randint(1, 9999)}",
            "reg": f"D-A{chr(65 + i % 26)}{chr(65 + i // 26 % 26)}{chr(65 + i // 676 % 26)}",
            "type": {"A1": "C172", "A2": "PC12", "A3": "A320", "A5": "B77W",
                     "A7": "EC35"}.get(cat), "desc": None, "operator": None,
            "lat": lat, "lon": lon, "alt_ft": alt, "on_ground": ground,
            "gs_kt": (rng.uniform(2, 15) if ground else
                      rng.uniform(70, 140) if light else rng.uniform(250, 490)),
            "track_deg": rng.uniform(0, 360),
            "vrate_fpm": 0 if ground else rng.choice([0, 0, 0, 64, -64, 1280, -960]),
            "squawk": squawk, "emergency": False, "military": rng.random() < 0.03,
            "category": cat, "seen_s": 0.0, "source": "mock",
            **no_extras(), "pos_source": "ADS-B",
            "alt_geom_ft": None if alt is None else alt + rng.randint(-4, 12) * 25,
        })
    if out:  # one guaranteed airborne emergency for testing the highlight
        out[0].update(callsign="MAYDAY1", squawk="7700", emergency=True, on_ground=False,
                      category="A3", type="A320", alt_ft=9000, alt_geom_ft=9150, gs_kt=280.0,
                      vrate_fpm=-1500)
    return out


class MockSource(Source):
    key = "mock"
    name = "Mock (offline)"
    min_interval = 1.0
    min_spacing = 0.2

    def __init__(self, count: int = 300, outage: tuple[float, float] | None = None,
                 seed: int = 42):
        """outage = (start_s, end_s) after start during which every fetch fails."""
        rng = random.Random(seed)
        base: list[dict] = []
        fx = FIXTURES / "adsblol_area.json"
        if fx.exists():
            base = parse_adsbx(json.loads(fx.read_text()), "mock")
        base += _synthetic(count, rng)
        self.tracks = [_Track(a, rng) for a in base]
        self.outage = outage
        self.t0 = time.monotonic()

    def _check(self):
        t = time.monotonic() - self.t0
        if self.outage and self.outage[0] <= t < self.outage[1]:
            raise SourceError("Mock: simulated network outage")
        return t

    def all(self, t: float) -> list[dict]:
        return [tr.at(t) for tr in self.tracks]

    def fetch_area(self, lat, lon, radius_nm, bbox):
        t = self._check()
        return [a for a in self.all(t) if distance_nm(lat, lon, a["lat"], a["lon"]) <= radius_nm]

    def fetch_world(self):
        return self.all(self._check())

    def fetch_trace(self, hex_):
        """The last 30 minutes of the simulated orbit, every 20 s. Airborne aircraft climb
        from the ground during the first 15 minutes, so the altitude colours show."""
        t = self._check()
        tr = next((tr for tr in self.tracks if tr.base["hex"] == hex_), None)
        if tr is None or tr.gs <= 0:
            return []
        now = time.time()
        out = []
        for back in range(1800, 0, -20):
            a = tr.at(t - back)
            alt = a["alt_ft"]
            if alt is not None:
                climb = min(1.0, (1800 - back) / 900)
                alt = int(alt * climb) if climb > 0 else None  # None = on the ground
            out.append([round(now - back, 1), a["lat"], a["lon"], alt])
        return out

    def lookup_one(self, kind, value):
        t = self._check()
        field = {"hex": "hex", "callsign": "callsign", "reg": "reg"}[kind]
        v = value.lower() if kind == "hex" else value.upper()
        return [a for a in self.all(t) if (a.get(field) or "").upper() == v.upper()]
