# SPDX-License-Identifier: GPL-3.0-only
"""Common source interface, HTTP helper, errors and rate limiting."""
from __future__ import annotations

import json
import math
import re
import threading
import time
from abc import ABC, abstractmethod

import requests

from squawk import HTTP_TIMEOUT_S, USER_AGENT

EMERGENCY_SQUAWKS = {"7500", "7600", "7700"}
MAX_RADIUS_NM = 250


def distance_nm(lat1, lon1, lat2, lon2) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 3440.065 * math.asin(math.sqrt(min(1.0, a)))



def clean_str(v, max_len: int) -> str | None:
    """API text -> stripped, printable, length-capped string (None if empty). Everything that
    reaches the page goes through this; the page escapes it again on top."""
    if v is None or isinstance(v, (dict, list, bool)):
        return None
    s = "".join(c for c in str(v) if c.isprintable()).strip()
    return s[:max_len] or None


EXTRA_KEYS = ("alt_geom_ft", "sel_alt_ft", "ias_kt", "tas_kt", "mach", "wind_dir", "wind_kt",
              "oat_c", "pos_source", "year")


def no_extras() -> dict:
    """The optional detail fields of the aircraft model, all unknown."""
    return dict.fromkeys(EXTRA_KEYS)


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

MAX_RESPONSE_BYTES = 20 * 1024 * 1024  # decoded; protects against huge or endless responses
PROXY_SCHEMES = ("socks5h", "socks5", "http")


# ------------------------------------------------------------------ proxy
class ProxyConfig:
    """The proxy all API requests go through (None = direct). If it is set but unusable,
    every request fails instead of silently going direct ("fail closed")."""

    def __init__(self):
        self.url: str | None = None
        self.error: str | None = None
        self.generation = 0

    def set(self, url: str | None) -> None:
        self.url, self.error = None, None
        url = (url or "").strip()
        if url:
            try:
                self.url = validate_proxy(url)
            except ValueError as e:
                self.error = str(e)
        self.generation += 1


PROXY = ProxyConfig()


def validate_proxy(url: str) -> str:
    """Return the normalized proxy URL or raise ValueError with a user-facing reason."""
    from urllib.parse import urlsplit
    try:
        u = urlsplit(url.strip())
        port = u.port
    except ValueError:
        raise ValueError("proxy: not a valid URL") from None
    if u.scheme not in PROXY_SCHEMES:
        raise ValueError("proxy: use socks5h://, socks5:// or http://")
    if not u.hostname or port is None:
        raise ValueError("proxy: host and port are required, e.g. socks5h://127.0.0.1:9050")
    if u.username or u.password:
        raise ValueError("proxy: user names and passwords in the proxy URL are not supported")
    if u.path not in ("", "/") or u.query or u.fragment:
        raise ValueError("proxy: the URL must be just scheme://host:port")
    if u.scheme.startswith("socks"):
        try:
            import socks  # noqa: F401  (PySocks, needed by requests for SOCKS)
        except ImportError:
            raise ValueError("proxy: SOCKS needs PySocks (Arch: python-pysocks)") from None
    host = f"[{u.hostname}]" if ":" in u.hostname else u.hostname
    return f"{u.scheme}://{host}:{port}"


def chromium_proxy_flag(url: str) -> str:
    """--proxy-server value for QtWebEngine. Chromium resolves DNS through SOCKS5 itself."""
    return "--proxy-server=" + url.replace("socks5h://", "socks5://", 1)


def _session() -> requests.Session:
    s = getattr(_local, "session", None)
    if s is None:
        s = requests.Session()
        s.headers["User-Agent"] = USER_AGENT
        s.max_redirects = 0
        _local.session = s
        s.proxy_generation = -1
    if s.proxy_generation != PROXY.generation:
        s.proxies = {"http": PROXY.url, "https": PROXY.url} if PROXY.url else {}
        # with a proxy, ignore HTTP(S)_PROXY / NO_PROXY so nothing can route around it
        s.trust_env = PROXY.url is None
        s.proxy_generation = PROXY.generation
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


class Quota:
    """Server-reported request quota, read from rate-limit response headers."""

    def __init__(self):
        self.limit: int | None = None
        self.remaining: int | None = None
        self.reset_at: float | None = None  # monotonic time when the window resets
        self.window_s: float | None = None
        self.updated: float | None = None

    @staticmethod
    def _first_int(v):
        m = re.match(r"\s*(\d+)", v or "")
        return int(m.group(1)) if m else None

    def update(self, headers) -> None:
        rem = headers.get("x-ratelimit-remaining") or headers.get("X-Rate-Limit-Remaining")
        rem = self._first_int(rem)
        if rem is None:
            return
        now = time.monotonic()
        self.remaining, self.updated = rem, now
        lim = headers.get("x-ratelimit-limit") or ""
        self.limit = self._first_int(lim) or self.limit
        w = re.search(r"w=(\d+)", lim)
        self.window_s = float(w.group(1)) if w else self.window_s
        reset = self._first_int(headers.get("x-ratelimit-reset"))
        self.reset_at = now + reset if reset is not None else None

    @property
    def known(self) -> bool:
        return self.remaining is not None

    def seconds_to_reset(self) -> float | None:
        if self.reset_at is None:
            return None
        return max(0.0, self.reset_at - time.monotonic())


def _reject_constant(name):
    raise ValueError(f"non-standard JSON constant {name}")  # NaN / Infinity


def _read_body(resp: requests.Response, name: str, max_bytes: int | None = None) -> bytes:
    max_bytes = MAX_RESPONSE_BYTES if max_bytes is None else max_bytes
    chunks, size = [], 0
    deadline = time.monotonic() + 3 * HTTP_TIMEOUT_S  # no endless trickling responses either
    for chunk in resp.iter_content(64 * 1024):
        size += len(chunk)
        if size > max_bytes:
            raise SourceError(f"{name}: response too large")
        if time.monotonic() > deadline:
            raise SourceError(f"{name}: response took too long")
        chunks.append(chunk)
    return b"".join(chunks)


def http_request(method: str, url: str, name: str, limiter: RateLimiter | None = None,
                 quota: Quota | None = None, none_on: tuple[int, ...] = (), raw: bool = False,
                 max_bytes: int | None = None, **kw):
    """Perform an HTTP request and return decoded JSON, raising SourceError on any failure.
    Status codes in ``none_on`` (e.g. 404 = "not known") return None instead of raising.
    With ``raw`` the result is (body bytes, Content-Type) instead of JSON.

    HTTPS only, TLS verified, redirects are never followed (a redirect could carry the
    OpenSky secret elsewhere or downgrade to http), and the body is capped in size."""
    if not url.startswith("https://"):
        raise SourceError(f"{name}: refusing non-HTTPS URL")
    if PROXY.error:
        raise SourceError(f"{name}: {PROXY.error} — not connecting without it")
    if limiter:
        limiter.wait()
    kw.setdefault("timeout", HTTP_TIMEOUT_S)
    kw["allow_redirects"] = False
    kw["stream"] = True
    kw.pop("verify", None)  # never allow switching off certificate checks
    try:
        resp = _session().request(method, url, **kw)
        try:
            if quota is not None:
                quota.update(resp.headers)
            if resp.status_code in none_on:
                return None
            body = _read_body(resp, name, max_bytes)
        finally:
            resp.close()
    except requests.Timeout:
        raise SourceError(f"{name}: request timed out") from None
    except requests.RequestException as e:
        via = " via proxy" if PROXY.url else ""
        raise SourceError(f"{name}: network error{via} ({type(e).__name__})") from None
    if 300 <= resp.status_code < 400:
        raise SourceError(f"{name}: unexpected redirect (HTTP {resp.status_code})")
    if resp.status_code == 429:
        raise SourceError(f"{name}: rate limited (HTTP 429)", _retry_after(resp))
    if resp.status_code >= 400:
        detail = ""
        try:
            detail = str(json.loads(body).get("error", "")).strip()
            detail = "".join(c for c in detail if c.isprintable())
            if len(detail) > 120:
                detail = detail[:117].rsplit(" ", 1)[0] + "…"
        except Exception:
            pass
        msg = f"{name}: HTTP {resp.status_code}" + (f" — {detail}" if detail else "")
        raise SourceError(msg, _retry_after(resp))
    if raw:
        return body, resp.headers.get("Content-Type", "")
    try:
        return json.loads(body, parse_constant=_reject_constant)
    except ValueError:
        raise SourceError(f"{name}: invalid JSON response") from None


# ------------------------------------------------------------------ privacy
GRID_DEG = 0.5  # query centers snap to this grid (~55 km north-south)
RADIUS_STEP_NM = 25


def coarse_query(lat: float, lon: float, radius_nm: float,
                 bbox: tuple[float, float, float, float]):
    """Blur the area query so servers learn a grid cell, not where exactly you're looking.

    The center snaps to a 0.5° grid; the radius grows so the circle still covers the view and
    is rounded up to 25 nm steps (max 250). Returns (lat, lon, radius_nm, bbox), all computed
    from the blurred center and radius only; the exact view never leaves the machine."""
    slat = max(-90.0, min(90.0, round(lat / GRID_DEG) * GRID_DEG))
    slon = round(lon / GRID_DEG) * GRID_DEG
    slon = (slon + 180.0) % 360.0 - 180.0
    need = distance_nm(slat, slon, lat, lon) + radius_nm
    r = math.ceil(need / RADIUS_STEP_NM) * RADIUS_STEP_NM
    r = float(max(RADIUS_STEP_NM, min(MAX_RADIUS_NM, r)))
    # The bbox (used by OpenSky) is derived from the blurred circle only. Snapping the view
    # bbox separately would leak a second, offset grid and so a finer position.
    dlat = r / 60.0
    dlon = min(180.0, r / (60.0 * max(0.05, math.cos(math.radians(slat)))))
    w, e = slon - dlon, slon + dlon
    if w < -180.0 or e > 180.0:  # crosses the date line; a bbox can't wrap, so take all longitudes
        w, e = -180.0, 180.0
    sb = (max(-90.0, slat - dlat), w, min(90.0, slat + dlat), e)
    return slat, slon, r, sb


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
    quota: Quota | None = None  # filled from response headers when the server reports one

    @abstractmethod
    def fetch_area(self, lat: float, lon: float, radius_nm: float,
                   bbox: tuple[float, float, float, float]) -> list[dict]:
        """Aircraft around a point. bbox = (south, west, north, east)."""

    @abstractmethod
    def lookup_one(self, kind: str, value: str) -> list[dict]:
        """kind is 'hex', 'callsign' or 'reg'."""

    def fetch_trace(self, hex_: str) -> list[list]:
        """Positions of the aircraft's current flight before now, oldest first:
        [[unix_time, lat, lon, alt_ft_or_None], ...]. Empty if the source has no history."""
        return []

    def lookup(self, query: str) -> list[dict]:
        for kind, value in classify_query(query):
            hits = self.lookup_one(kind, value)
            if hits:
                return hits
        return []
