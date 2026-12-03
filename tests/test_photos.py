# SPDX-License-Identifier: GPL-3.0-only
"""Aircraft photos. All responses here are hand-written (invented photographers and ids);
no recorded provider responses are committed."""
import base64

import pytest

from squawk import USER_AGENT
from squawk.sources import photos
from squawk.sources.base import SourceError
from squawk.sources.photos import AirportData, MockPhotos, Planespotters, image_data_url

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
AD = {"status": 200, "count": 1, "data": [{
    "image": "https://airport-data.com/images/aircraft/thumbnails/000/000/000000001.jpg",
    "link": "https://airport-data.com/aircraft/photo/000000001", "photographer": "Jane Example"}]}
PS = {"photos": [{"id": "1", "thumbnail": {"src": "https://t.plnspttrs.net/1/1_t.jpg"},
                  "thumbnail_large": {"src": "https://t.plnspttrs.net/1/1_280.jpg"},
                  "link": "https://www.planespotters.net/photo/1/x-example?utm_source=api",
                  "photographer": "John Example"}]}


@pytest.fixture
def fake(monkeypatch):
    """Replace http_request: JSON for the API URL, bytes for the image URL."""
    calls = []

    def install(api, image=JPEG, api_none=False):
        def req(method, url, name, limiter=None, raw=False, none_on=(), headers=None, **kw):
            calls.append((url, raw, headers or {}, kw))
            if raw:
                return image, "image/jpeg"
            return None if api_none else api
        monkeypatch.setattr(photos, "http_request", req)
    install.calls = calls
    return install


def test_airport_data(fake):
    fake(AD)
    p = AirportData().fetch("8880F8")
    assert p["photographer"] == "Jane Example" and p["source"] == "airport-data.com"
    assert p["link"] == AD["data"][0]["link"]
    assert base64.b64decode(p["src"].split(",", 1)[1]) == JPEG
    api, img = fake.calls
    assert api[0].endswith("?m=8880F8&n=1") and not api[2]  # default (anonymous) UA
    assert img[1] and img[3]["max_bytes"] == photos.MAX_IMAGE_BYTES


def test_planespotters_sends_contact_url_only_to_itself(fake):
    fake(PS)
    p = Planespotters().fetch("8880f8")
    assert p["photographer"] == "John Example" and "_280.jpg" not in p["src"]
    for url, _, headers, _ in fake.calls:
        assert headers["User-Agent"].startswith(USER_AGENT + " (+https://github.com/")
    assert fake.calls[1][0].endswith("_280.jpg")  # the larger thumbnail
    assert "github" not in USER_AGENT  # everything else stays anonymous


@pytest.mark.parametrize("item", [
    {"image": "http://airport-data.com/a.jpg"},                      # not https
    {"image": "https://evil.example/a.jpg"},                         # other host
    {"image": "https://airport-data.com.evil.example/a.jpg"},        # suffix trick
    {"image": "https://user@airport-data.com/a.jpg"},                # credentials
    {"image": "https://airport-data.com:8443/a.jpg"},                # odd port
    {"link": "javascript:alert(1)"},                                 # bad link
    {"link": "https://airport-data.com/x\" onclick=\"x"},            # quote in URL
    {"photographer": ""},                                            # no credit
    {"photographer": None},
])
def test_photo_without_valid_credit_or_url_is_dropped(fake, item):
    bad = {"data": [{**AD["data"][0], **item}]}
    fake(bad)
    assert AirportData().fetch("8880f8") is None
    assert len(fake.calls) == 1  # no image download either


def test_no_photo_cases(fake):
    fake(None, api_none=True)  # 404
    assert AirportData().fetch("8880f8") is None
    fake({"status": 404, "count": 0, "data": []})
    assert AirportData().fetch("8880f8") is None
    fake({"photos": []})
    assert Planespotters().fetch("8880f8") is None
    fake.calls.clear()
    assert AirportData().fetch("~1234ab") is None and Planespotters().fetch("x") is None
    assert fake.calls == []  # non-ICAO addresses are never looked up


def test_non_image_bytes_dropped(fake):
    fake(AD, image=b"<svg onload=alert(1)>")
    assert AirportData().fetch("8880f8") is None
    assert image_data_url(b"\x89PNG\r\n\x1a\n...").startswith("data:image/png;base64,")
    assert image_data_url(b"GIF89a") is None


def test_errors_propagate(monkeypatch):
    def boom(*a, **kw):
        raise SourceError("Photo lookup: HTTP 403")
    monkeypatch.setattr(photos, "http_request", boom)
    with pytest.raises(SourceError):
        AirportData().fetch("8880f8")


def test_photographer_text_cleaned(fake):
    fake({"data": [{**AD["data"][0], "photographer": "A\x00B‮ " + "x" * 200}]})
    p = AirportData().fetch("8880f8")
    assert "\x00" not in p["photographer"] and len(p["photographer"]) <= 80


def test_mock_photos():
    m = MockPhotos()
    got = [m.fetch(f"{0x3c8000 + i:06x}") for i in range(30)]
    assert any(g is None for g in got) and sum(g is not None for g in got) >= 15
    p = next(g for g in got if g)
    assert p["src"].startswith("data:image/png;base64,") and p["photographer"]


def test_photos_off_by_default(tmp_path):
    from PySide6.QtCore import QSettings
    from squawk.settings import Settings
    s = Settings(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), keyring=None)
    assert s.photo_source == "off"
    s.photo_source = "planespotters"
    assert s.photo_source == "planespotters"
    s.photo_source = "flickr"
    assert s.photo_source == "off"
