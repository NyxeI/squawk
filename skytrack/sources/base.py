# SPDX-License-Identifier: GPL-3.0-only
"""Common source interface, HTTP helper, errors and rate limiting."""
from __future__ import annotations

import re
import threading
import time
from abc import ABC, abstractmethod

import requests

from skytrack import HTTP_TIMEOUT_S, USER_AGENT

EMERGENCY_SQUAWKS = {"7500", "7600", "7700"}
MAX_RADIUS_NM = 250


class SourceError(Exception):
    """A fetch failed. ``retry_after`` (seconds) is set when the server asked us to wait."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class RateLimiter:
    """Enforces a minimum spacing between requests (thread-safe, blocking)."""

    def __init__(self, min_spacing_s: float):
        self.min_spacing_s = min_spacing_s
        self._lock = threading.Lock()
        self._last = float("-inf")

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            delay = self._last + self.min_spacing_s - now
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


_local = threading.local()


def _session() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = USER_AGENT
        _local.session = s
    return s


def _retry_after(resp: requests.Response) -> float | None:
    for h in ("Retry-After", "X-Rate-Limit-Retry-After-Seconds"):
        v = resp.headers.get(h)
        if v:
            try:
                return float(v)
            except ValueError:
                pass
    return None


def http_request(method: str, url: str, name: str, limiter: RateLimiter | None = None, **kw):
    """Perform an HTTP request and return decoded JSON, raising SourceError on any failure."""
    if limiter:
        limiter.wait()
    kw.setdefault("timeout", HTTP_TIMEOUT_S)
    try:
        resp = _session().request(method, url, **kw)
    except requests.Timeout:
        raise SourceError(f"{name}: request timed out") from None
    except requests.RequestException as e:
        raise SourceError(f"{name}: network error ({type(e).__name__})") from None
    if resp.status_code == 429:
        raise SourceError(f"{name}: rate limited (HTTP 429)", _retry_after(resp))
    if resp.status_code >= 400:
        detail = ""
        try:
            detail = str(resp.json().get("error", "")).strip()
            if len(detail) > 120:
                detail = detail[:117].rsplit(" ", 1)[0] + "…"
        except Exception:
            pass
        msg = f"{name}: HTTP {resp.status_code}" + (f" — {detail}" if detail else "")
        raise SourceError(msg, _retry_after(resp))
    try:
        return resp.json()
    except ValueError:
        raise SourceError(f"{name}: invalid JSON response") from None


HEX_RE = re.compile(r"^~?[0-9a-f]{6}$")


def classify_query(q: str) -> list[tuple[str, str]]:
    """Return the lookup kinds to try for a search string, most likely first."""
    q = q.strip()
    if not q:
        return []
    low = q.lower()
    kinds: list[tuple[str, str]] = []
    if HEX_RE.match(low):
        kinds.append(("hex", low))
    up = q.upper().replace(" ", "")
    if "-" in up:  # registrations like D-AIMA, TC-DCL
        kinds += [("reg", up), ("callsign", up)]
    else:
        kinds += [("callsign", up), ("reg", up)]
    return kinds


class Source(ABC):
    key: str = ""
    name: str = ""
    min_interval: float = 2.0  # smallest allowed poll interval (s)
    min_spacing: float = 1.0  # smallest gap between two area fetches (s), e.g. on rapid panning
    notice: str = ""  # optional warning shown in the UI

    @abstractmethod
    def fetch_area(self, lat: float, lon: float, radius_nm: float,
                   bbox: tuple[float, float, float, float]) -> list[dict]:
        """Aircraft around a point. bbox = (south, west, north, east)."""

    @abstractmethod
    def lookup_one(self, kind: str, value: str) -> list[dict]:
        """kind is 'hex', 'callsign' or 'reg'."""

    def lookup(self, query: str) -> list[dict]:
        for kind, value in classify_query(query):
            hits = self.lookup_one(kind, value)
            if hits:
                return hits
        return []
