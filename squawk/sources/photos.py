# SPDX-License-Identifier: GPL-3.0-only
"""Aircraft photos by ICAO hex, from airport-data.com or Planespotters.net.

Off by default: a lookup tells the provider which aircraft you selected. Both providers want
the photographer named and a link back to the photo page; the page always shows both, and a
result without them is dropped. The thumbnail is downloaded here (through the proxy, with
Squawk's User-Agent) and handed to the page as a data: URL, so the page's CSP needs no new
image host and the page itself never talks to the provider. Kept in memory only.
"""
from __future__ import annotations

import base64
import re
import struct
import zlib
from urllib.parse import urlsplit

from squawk import REPO_URL, USER_AGENT
from squawk.sources.base import RateLimiter, clean_str, http_request

MAX_IMAGE_BYTES = 1024 * 1024
HEX_RE = re.compile(r"^[0-9a-f]{6}$")  # non-ICAO (~) addresses have no photos
IMAGE_TYPES = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}


def _https_on(url, hosts: tuple[str, ...]) -> str | None:
    """url if it is https:// on one of hosts (or a subdomain of one), else None."""
    if not isinstance(url, str) or len(url) > 500 or any(c in url for c in "\\\"'<> \n\r\t"):
        return None
    try:
        u = urlsplit(url)
    except ValueError:
        return None
    host = (u.hostname or "").lower()
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        return None
    return url if any(host == h or host.endswith("." + h) for h in hosts) else None


def image_data_url(body: bytes) -> str | None:
    """JPEG/PNG bytes -> data: URL; anything else (by content, not by header) -> None."""
    for magic, mime in IMAGE_TYPES.items():
        if body.startswith(magic):
            return f"data:{mime};base64," + base64.b64encode(body).decode("ascii")
    return None


class PhotoProvider:
    key = name = ""
    IMAGE_HOSTS: tuple[str, ...] = ()
    LINK_HOSTS: tuple[str, ...] = ()
    headers: dict = {}

    def __init__(self, limiter: RateLimiter | None = None):
        self.limiter = limiter or RateLimiter(1.0)

    def parse(self, data) -> dict | None:
        """API response -> {"image", "link", "photographer"} (validated) or None."""
        raise NotImplementedError

    def _clean(self, image, link, photographer) -> dict | None:
        image, link = _https_on(image, self.IMAGE_HOSTS), _https_on(link, self.LINK_HOSTS)
        photographer = clean_str(photographer, 80) if isinstance(photographer, str) else None
        if not (image and link and photographer):
            return None  # never show a photo without its credit and link
        return {"image": image, "link": link, "photographer": photographer}

    def _url(self, hex_: str) -> str:
        raise NotImplementedError

    def fetch(self, hex_: str) -> dict | None:
        """{"src": data URL, "link", "photographer", "source"} or None if there is no photo.
        Raises SourceError on failure."""
        hex_ = hex_.lower()
        if not HEX_RE.match(hex_):
            return None
        data = http_request("GET", self._url(hex_), "Photo lookup", self.limiter,
                            none_on=(404,), headers=self.headers)
        p = self.parse(data) if data is not None else None
        if not p:
            return None
        body, _ = http_request("GET", p["image"], "Photo download", self.limiter, raw=True,
                               max_bytes=MAX_IMAGE_BYTES, headers=self.headers)
        src = image_data_url(body)
        if not src:
            return None
        return {"src": src, "link": p["link"], "photographer": p["photographer"],
                "source": self.name}


class AirportData(PhotoProvider):
    """airport-data.com: GET /api/ac_thumb.json?m=HEX&n=1 ->
    {"status": 200, "count": 1, "data": [{"image", "link", "photographer"}]}"""

    key, name = "airport-data", "airport-data.com"
    IMAGE_HOSTS = LINK_HOSTS = ("airport-data.com",)

    def _url(self, hex_):
        return f"https://airport-data.com/api/ac_thumb.json?m={hex_.upper()}&n=1"

    def parse(self, data):
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            return None
        for item in data["data"]:
            if isinstance(item, dict):
                return self._clean(item.get("image"), item.get("link"), item.get("photographer"))
        return None


class Planespotters(PhotoProvider):
    """Planespotters.net: GET /pub/photos/hex/{hex} -> {"photos": [{"thumbnail_large":
    {"src"}, "thumbnail": {"src"}, "link", "photographer"}]}.

    Its API refuses User-Agents without a contact URL or email (HTTP 403), so requests to it,
    and only to it, carry the project's repository URL."""

    key, name = "planespotters", "Planespotters.net"
    IMAGE_HOSTS = ("plnspttrs.net",)
    LINK_HOSTS = ("planespotters.net",)
    headers = {"User-Agent": f"{USER_AGENT} (+{REPO_URL})"}

    def _url(self, hex_):
        return f"https://api.planespotters.net/pub/photos/hex/{hex_}"

    def parse(self, data):
        if not isinstance(data, dict) or not isinstance(data.get("photos"), list):
            return None
        for item in data["photos"]:
            if not isinstance(item, dict):
                continue
            thumb = item.get("thumbnail_large") or item.get("thumbnail")
            src = thumb.get("src") if isinstance(thumb, dict) else None
            return self._clean(src, item.get("link"), item.get("photographer"))
        return None


PROVIDERS = {p.key: p for p in (AirportData, Planespotters)}
PHOTO_CHOICES = ("off",) + tuple(PROVIDERS)


def _png(w: int, h: int, pixel) -> bytes:
    """A tiny PNG encoder for the simulated photos (no image library needed)."""
    raw = b"".join(b"\x00" + b"".join(bytes(pixel(x, y)) for x in range(w)) for y in range(h))

    def chunk(t, d):
        return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


class MockPhotos:
    """Offline: a generated sky picture for about two thirds of the aircraft."""

    key, name = "mock", "mock photos"

    def fetch(self, hex_: str) -> dict | None:
        h = zlib.crc32(hex_.lower().encode())
        if not HEX_RE.match(hex_.lower()) or h % 3 == 0:
            return None
        hue = h % 60

        def px(x, y):
            return (60 + hue + y, 120 + y, 200 + y // 2) if y < 60 else (70, 110 - y // 4, 60)
        return {"src": image_data_url(_png(120, 80, px)), "photographer": "Simulated",
                "link": "https://airport-data.com/", "source": self.name}
