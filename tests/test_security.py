# SPDX-License-Identifier: GPL-3.0-only
"""Privacy and hardening: blurred queries, proxy, HTTP limits, input caps, page files, secrets."""
import hashlib
import json
import math
import random
import sys
import types
from pathlib import Path

import pytest

from squawk import USER_AGENT
from squawk.sources import base
from squawk.sources.adsbx_v2 import parse_adsbx
from squawk.sources.base import (PROXY, SourceError, chromium_proxy_flag, clean_str,
                                 coarse_query, distance_nm, http_request, validate_proxy)

ROOT = Path(__file__).resolve().parent.parent
FX = Path(__file__).parent / "fixtures"


# ------------------------------------------------------------------ what leaves the machine
def test_user_agent_has_no_account_link():
    assert USER_AGENT.startswith("Squawk/") and "github" not in USER_AGENT and "+" not in USER_AGENT


def test_coarse_query_covers_view_and_hides_position():
    rng = random.Random(1)
    for _ in range(2000):
        lat, lon = rng.uniform(-80, 80), rng.uniform(-180, 180)
        r = rng.choice([0.5, 3, 20, 80, 200, 250])
        bbox = (lat - r / 60, lon - 1, lat + r / 60, lon + 1)
        qlat, qlon, qr, qb = coarse_query(lat, lon, r, bbox)
        assert qlat * 2 == round(qlat * 2) and qlon * 2 == round(qlon * 2)  # on the 0.5° grid
        assert qr % 25 == 0 and 25 <= qr <= 250
        if r + distance_nm(qlat, qlon, lat, lon) <= 250:  # the whole view is still covered
            assert qr >= r + distance_nm(qlat, qlon, lat, lon) - 1e-9
        # the bbox is the square around the blurred circle, so it reveals nothing finer
        dlon = min(180.0, qr / (60 * max(0.05, math.cos(math.radians(qlat)))))
        w, e = qlon - dlon, qlon + dlon
        if w < -180 or e > 180:
            w, e = -180, 180
        assert qb == pytest.approx((max(-90, qlat - qr / 60), w, min(90, qlat + qr / 60), e))


def test_coarse_query_bbox_from_circle_only():
    lat, lon, r, b = coarse_query(50.10, 8.61, 30, (49.6, 7.8, 50.6, 9.4))
    assert b == pytest.approx((lat - r / 60, lon - r / (60 * math.cos(math.radians(lat))),
                               lat + r / 60, lon + r / (60 * math.cos(math.radians(lat)))))


def test_coarse_query_same_cell_same_request():
    # two different spots inside one cell, zoomed in: the server can't tell them apart
    a = coarse_query(50.10, 8.61, 2.0, (50.08, 8.58, 50.12, 8.64))
    b = coarse_query(49.90, 8.40, 2.0, (49.88, 8.37, 49.92, 8.43))
    assert a == b


def test_coarse_query_wrapped_longitude():
    assert coarse_query(50.0, 370.2, 30, (49.7, 369.8, 50.3, 370.6)) == \
        coarse_query(50.0, 10.2, 30, (49.7, 9.8, 50.3, 10.6))


def test_coarse_query_date_line():
    # Fiji at 179.8°E: the center snaps to -180; the OpenSky box must still cover both sides
    from squawk.sources.opensky import clamp_bbox
    lat, lon, r, b = coarse_query(-17.0, 179.8, 100, (-18.7, 178.0, -15.3, 181.6))
    assert b[1] == -180 and b[3] == 180
    s, w, n, e = clamp_bbox(lat, lon, r, b)
    assert (w, e) == (-180, 180)  # 178°E and 178°W both inside


# ------------------------------------------------------------------ proxy
@pytest.fixture
def fake_pysocks(monkeypatch):
    monkeypatch.setitem(sys.modules, "socks", types.ModuleType("socks"))


@pytest.fixture
def clean_proxy():
    yield
    PROXY.set(None)


def test_validate_proxy(fake_pysocks):
    assert validate_proxy(" socks5h://127.0.0.1:9050 ") == "socks5h://127.0.0.1:9050"
    assert validate_proxy("http://proxy.example:3128/") == "http://proxy.example:3128"
    assert validate_proxy("socks5://[::1]:1080") == "socks5://[::1]:1080"
    for bad in ["127.0.0.1:9050", "https://p:1", "socks4://p:1", "socks5h://p", "socks5h://:1",
                "socks5h://u:pw@p:1", "http://p:1/path", "http://p:99999", "ftp://p:1"]:
        with pytest.raises(ValueError):
            validate_proxy(bad)


def test_socks_needs_pysocks(monkeypatch):
    monkeypatch.setitem(sys.modules, "socks", None)  # import fails
    with pytest.raises(ValueError, match="PySocks"):
        validate_proxy("socks5h://127.0.0.1:9050")


def test_chromium_flag():
    assert chromium_proxy_flag("socks5h://127.0.0.1:9050") == "--proxy-server=socks5://127.0.0.1:9050"
    assert chromium_proxy_flag("http://p:3128") == "--proxy-server=http://p:3128"


def test_session_follows_proxy_setting(fake_pysocks, clean_proxy):
    PROXY.set("socks5h://127.0.0.1:9050")
    s = base._session()
    assert s.proxies == {"http": "socks5h://127.0.0.1:9050", "https": "socks5h://127.0.0.1:9050"}
    assert s.trust_env is False  # HTTP(S)_PROXY / NO_PROXY can't route around it
    PROXY.set(None)
    s = base._session()
    assert s.proxies == {} and s.trust_env is True


def test_bad_proxy_fails_closed(monkeypatch, clean_proxy):
    PROXY.set("not a proxy")
    assert PROXY.url is None and PROXY.error

    def never(*a, **kw):
        raise AssertionError("must not connect without the proxy")
    monkeypatch.setattr(base._session(), "request", never)
    with pytest.raises(SourceError, match="not connecting"):
        http_request("GET", "https://example.invalid/", "Test")


# ------------------------------------------------------------------ HTTP limits
class _Resp:
    def __init__(self, status=200, body=b"{}", headers=None):
        self.status_code, self.headers, self._raw = status, headers or {}, body

    def iter_content(self, n):
        for i in range(0, len(self._raw), n):
            yield self._raw[i:i + n]

    def close(self):
        pass


@pytest.fixture
def fake_http(monkeypatch):
    calls = []

    def install(resp):
        def request(method, url, **kw):
            calls.append(kw)
            return resp
        monkeypatch.setattr(base._session(), "request", request)
    install.calls = calls
    return install


def test_https_only(fake_http):
    fake_http(_Resp())
    with pytest.raises(SourceError, match="non-HTTPS"):
        http_request("GET", "http://example.invalid/", "Test")
    assert fake_http.calls == []


def test_redirects_never_followed_tls_never_off(fake_http):
    fake_http(_Resp(302, b"", {"Location": "http://evil.invalid/"}))
    with pytest.raises(SourceError, match="redirect"):
        http_request("GET", "https://example.invalid/", "Test", verify=False)
    kw = fake_http.calls[-1]
    assert kw["allow_redirects"] is False and "verify" not in kw and kw["stream"] is True


def test_response_size_cap(fake_http, monkeypatch):
    monkeypatch.setattr(base, "MAX_RESPONSE_BYTES", 1000)
    fake_http(_Resp(200, b"[" + b"1," * 2000 + b"1]"))
    with pytest.raises(SourceError, match="too large"):
        http_request("GET", "https://example.invalid/", "Test")


def test_nan_and_infinity_rejected(fake_http):
    for body in (b'{"lat": NaN}', b'{"lat": Infinity}', b'{"lat": -Infinity}'):
        fake_http(_Resp(200, body))
        with pytest.raises(SourceError, match="invalid JSON"):
            http_request("GET", "https://example.invalid/", "Test")


def test_error_detail_is_printable(fake_http):
    fake_http(_Resp(400, json.dumps({"error": "bad\x1b[31m\nthing"}).encode()))
    with pytest.raises(SourceError) as e:
        http_request("GET", "https://example.invalid/", "Test")
    assert "\x1b" not in e.value.message and "\n" not in e.value.message


# ------------------------------------------------------------------ input caps
def test_clean_str():
    assert clean_str("  DLH400 \n", 8) == "DLH400"
    assert clean_str("A" * 50, 8) == "A" * 8
    assert clean_str("\x00\x1b[2J", 8) == "[2J"
    assert clean_str({"x": 1}, 8) is None and clean_str(True, 8) is None and clean_str("  ", 8) is None


def test_malicious_fixture_is_tamed():
    raw = json.loads((FX / "adsbx_malicious.json").read_text())
    out = parse_adsbx(raw, "adsb.fi")
    assert len(out) == 1  # out-of-range / broken entries dropped
    a = out[0]
    assert len(a["callsign"]) <= 8 and len(a["reg"]) <= 12 and len(a["type"]) <= 8
    assert len(a["desc"]) <= 100 and len(a["operator"]) <= 100 and len(a["category"]) <= 2
    assert all(c.isprintable() for v in a.values() if isinstance(v, str) for c in v)


def test_bridge_validation(qapp_or_skip):
    from squawk.bridge import Bridge
    b = Bridge()
    got = {"sel": [], "q": [], "view": []}
    b.selected.connect(lambda h, _auto: got["sel"].append(h))
    b.searchRequested.connect(got["q"].append)
    b.viewChanged.connect(got["view"].append)
    for h in ["3c6444", "~2a0b1c", ""]:
        b.select(h)
    for h in ["<img>", "3C6444", "abc", "3c6444; drop"]:
        b.select(h)
    assert got["sel"] == ["3c6444", "~2a0b1c", ""]
    b.search("x" * 500)
    assert got["q"] == ["x" * 32]
    good = {"lat": 50, "lon": 8, "zoom": 8, "radius_nm": 60, "bbox": [49, 7, 51, 9]}
    b.onViewChanged(json.dumps(good))
    for bad in [dict(good, lat=91), dict(good, radius_nm=-1), dict(good, bbox=[1, 2]),
                dict(good, zoom=99), dict(good, lon="x")]:
        b.onViewChanged(json.dumps(bad))
    b.onViewChanged('{"lat": NaN, "lon": 8, "zoom": 8, "radius_nm": 1, "bbox": [1,2,3,4]}')
    assert len(got["view"]) == 1


@pytest.fixture
def qapp_or_skip():
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.instance() or QCoreApplication([])


# ------------------------------------------------------------------ page files
def test_scheme_serves_only_web_files(tmp_path):
    pytest.importorskip("PySide6.QtWebEngineCore", exc_type=ImportError)
    from squawk.webscheme import resolve
    web = ROOT / "web"
    assert resolve(web, "/index.html")[1] == b"text/html"
    assert resolve(web, "/leaflet/leaflet.js")[1] == b"text/javascript"
    for bad in ["/../squawk/app.py", "/../../../../etc/passwd", "/%2e%2e/LICENSE", "/leaflet/LICENSE",
                "/nope.js", "/", "/leaflet"]:
        assert resolve(web, bad) is None, bad
    # a symlink inside web/ pointing outside must not be followed out
    (tmp_path / "web").mkdir()
    (tmp_path / "secret.js").write_text("x")
    try:
        (tmp_path / "web" / "link.js").symlink_to(tmp_path / "secret.js")
    except OSError:  # Windows without developer mode may not create symlinks
        pytest.skip("cannot create symlinks here")
    assert resolve(tmp_path / "web", "/link.js") is None


@pytest.mark.parametrize("bad", [
    "/..\\squawk\\app.py", "/leaflet\\leaflet.js", "/..%5Csquawk%5Capp.py",
    "/C:/Windows/win.ini", "/c:\\windows\\win.ini", "//server/share/x.js",
    "/index.html:stream", "/NUL.js", "/con.css", "/INDEX.HTML", "/leaflet/LEAFLET.JS"])
def test_scheme_windows_style_paths_refused(bad):
    """Backslashes, drive letters, UNC paths, NTFS streams, reserved device names and
    case variants. They matter on Windows; refusing them everywhere keeps the rules the same
    on Linux and Windows."""
    pytest.importorskip("PySide6.QtWebEngineCore", exc_type=ImportError)
    from squawk.webscheme import resolve
    assert resolve(ROOT / "web", bad) is None


LEAFLET_SHA256 = {  # official leaflet@1.9.4 dist files (checked against unpkg/npm 2026-12-03)
    "leaflet.js": "db49d009c841f5ca34a888c96511ae936fd9f5533e90d8b2c4d57596f4e5641a",
    "leaflet.css": "a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6",
}


@pytest.mark.parametrize("name", sorted(LEAFLET_SHA256))
def test_vendored_leaflet_untouched(name):
    data = (ROOT / "web" / "leaflet" / name).read_bytes()
    assert hashlib.sha256(data).hexdigest() == LEAFLET_SHA256[name]


def test_csp_present():
    html = (ROOT / "web" / "index.html").read_text()
    assert 'http-equiv="Content-Security-Policy"' in html
    assert "script-src 'self';" in html and "unsafe-eval" not in html and "connect-src 'none'" in html


# ------------------------------------------------------------------ secrets
class FakeKeyring:
    def __init__(self, fail=False):
        self.store, self.fail, self.calls = {}, fail, 0

    def _io(self):
        self.calls += 1
        if self.fail:
            raise RuntimeError("locked")

    def get_password(self, service, key):
        self._io()
        return self.store.get((service, key))

    def set_password(self, service, key, value):
        self._io()
        self.store[(service, key)] = value

    def delete_password(self, service, key):
        self._io()
        self.store.pop((service, key), None)


def _settings(tmp_path, kr):
    from PySide6.QtCore import QSettings
    from squawk.settings import Settings
    return Settings(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), keyring=kr)


def test_secrets_go_to_keyring_and_migrate(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    ini = tmp_path / "s.ini"
    old = _settings(tmp_path, None)  # older version: plain text
    old.opensky_credentials = ("my-id", "s3cret")
    old.adsblol_key = "lolkey"
    assert "s3cret" in ini.read_text()

    kr = FakeKeyring()
    s = _settings(tmp_path, kr)  # first start with a keyring: moved
    text = ini.read_text()
    assert "s3cret" not in text and "lolkey" not in text and "my-id" in text
    assert s.opensky_credentials == ("my-id", "s3cret") and s.adsblol_key == "lolkey"
    if sys.platform != "win32":  # Windows: the per-user ACLs of %APPDATA% protect it instead
        assert oct(ini.stat().st_mode & 0o777) == "0o600"

    s.adsblol_key = ""  # clearing deletes it from the keyring too
    assert s.adsblol_key == "" and ("Squawk", "adsblol/api_key") not in kr.store


@pytest.mark.skipif(sys.platform == "win32", reason="Linux/Unix file modes")
def test_settings_file_private_on_unix(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    _settings(tmp_path, None).adsblol_key = "k"
    assert oct((tmp_path / "s.ini").stat().st_mode & 0o777) == "0o600"


def test_settings_protect_never_raises(tmp_path, monkeypatch):
    """_protect takes the Windows branch (no chmod) or the Unix one; neither may fail."""
    pytest.importorskip("PySide6.QtCore")
    for platform in ("win32", "linux"):
        monkeypatch.setattr(sys, "platform", platform)
        s = _settings(tmp_path / platform, None)
        s.adsblol_key = "k"
        assert s.adsblol_key == "k"


def test_profile_dir_moves_settings(tmp_path, monkeypatch):
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QSettings
    from squawk.settings import Settings
    default = Path(QSettings(QSettings.IniFormat, QSettings.UserScope, "x", "y").fileName())
    monkeypatch.setenv("SQUAWK_PROFILE_DIR", str(tmp_path))
    try:
        s = Settings(keyring=None)
        assert Path(s.q.fileName()) == tmp_path.resolve() / "config" / "Squawk" / "Squawk.ini"
    finally:  # QSettings.setPath is process-wide: put the default back for later tests
        monkeypatch.delenv("SQUAWK_PROFILE_DIR")
        QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(default.parent.parent))


def test_keyring_failure_falls_back_to_file(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    s = _settings(tmp_path, FakeKeyring(fail=True))
    s.adsblol_key = "lolkey"
    assert s.adsblol_key == "lolkey" and "lolkey" in (tmp_path / "s.ini").read_text()


def test_fresh_profile_never_touches_keyring(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    kr = FakeKeyring()
    s = _settings(tmp_path, kr)
    assert s.adsblol_key == "" and s.opensky_credentials == ("", "") and kr.calls == 0


def test_remember_view_off(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from squawk.settings import DEFAULT_VIEW
    s = _settings(tmp_path, None)
    s.view = (48.1, 11.5, 10)
    assert s.view == (48.1, 11.5, 10)
    s.remember_view = False
    s.sync()
    assert s.view == DEFAULT_VIEW and "48.1" not in (tmp_path / "s.ini").read_text()
    s.view = (40.0, -3.0, 9)
    assert s.view == DEFAULT_VIEW


def test_secret_survives_run_without_keyring(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    kr = FakeKeyring()
    _settings(tmp_path, kr).opensky_credentials = ("my-id", "s3cret")
    s = _settings(tmp_path, None)  # keyring unavailable this run; field shows empty
    s.opensky_credentials = s.opensky_credentials  # user presses Save in Settings
    assert _settings(tmp_path, kr).opensky_credentials == ("my-id", "s3cret")
