# SPDX-License-Identifier: GPL-3.0-only
"""Persistent settings (QSettings, INI format): ~/.config/Squawk/Squawk.ini on Linux,
%APPDATA%\\Squawk\\Squawk.ini on Windows."""
from __future__ import annotations

import json
import logging
import math
import os
import shutil
import sys
from pathlib import Path

from PySide6.QtCore import QSettings

from squawk.sources import DEFAULT_SOURCE, SOURCES
from squawk.sources.base import clean_str

DEFAULT_VIEW = (50.0379, 8.5622, 8)  # Frankfurt
OW_TRIGGERS = ("military", "fastjet", "supersonic", "emergency")
OW_MAX_INNER = 4  # plus the watch circle: 5 circles
OW_DEFAULT_CIRCLES = [{"name": "Overhead", "diameter_km": 1.0, "priority": False}]
KEYRING_SERVICE = "Squawk"
SECRET_KEYS = ("opensky/client_secret", "adsblol/api_key")
log = logging.getLogger(__name__)


def profile_dir() -> Path | None:
    """SQUAWK_PROFILE_DIR=DIR keeps settings (DIR/config), the web profile (DIR/data) and the
    tile cache (DIR/cache) below DIR, for tests and throwaway runs. It works the same on Linux
    and Windows; XDG_CONFIG_HOME etc. only move them on Linux (Windows takes AppData from the
    shell's known folders, not from the environment)."""
    d = os.environ.get("SQUAWK_PROFILE_DIR")
    return Path(d).resolve() if d else None


def _system_keyring():
    """The `keyring` module if installed and backed by a real store (KWallet, GNOME Keyring,
    any Secret Service), else None. Optional: without it secrets stay in the 0600 INI file."""
    try:
        import keyring
        from keyring.backends import fail
    except ImportError:
        return None
    try:
        kr = keyring.get_keyring()
    except Exception:
        return None
    if isinstance(kr, fail.Keyring) or getattr(kr, "priority", 0) <= 0:
        return None
    return keyring


class Settings:
    def __init__(self, qsettings: QSettings | None = None, keyring="system"):
        """keyring: an object with get/set/delete_password (tests), None (INI only), or
        "system" for the installed keyring module, if any."""
        self.q = qsettings or self._open()
        self.keyring = _system_keyring() if keyring == "system" else keyring
        self._protect()
        self._migrate_secrets()

    @staticmethod
    def _open() -> QSettings:
        if (d := profile_dir()) is not None:
            QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, str(d / "config"))
        q = QSettings(QSettings.IniFormat, QSettings.UserScope, "Squawk", "Squawk")
        new = Path(q.fileName())
        # The app was called "SkyTrack" until 2026-12-02: take over its settings once.
        old = new.parent.parent / "SkyTrack" / "SkyTrack.ini"
        if not new.exists() and old.is_file():
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(old, new)
                q = QSettings(QSettings.IniFormat, QSettings.UserScope, "Squawk", "Squawk")
            except OSError:
                pass
        return q

    def _protect(self):
        """Keep the file private (it may hold the OpenSky client secret). Creating it 0600
        up front matters because QSettings also writes on its own; it keeps the mode."""
        path = Path(self.q.fileName())
        if sys.platform == "win32":
            # Windows: chmod only toggles the read-only bit. %APPDATA% is already limited to
            # the user by its ACLs, so only make sure the folder exists.
            try:
                path.parent.mkdir(parents=True, exist_ok=True)
            except OSError:
                pass
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.parent.chmod(0o700)
            if not path.exists():
                path.touch(0o600)
            os.chmod(path, 0o600)
        except OSError:
            pass

    def _get(self, key, default, cast):
        v = self.q.value(key, default)
        try:
            return cast(v)
        except (TypeError, ValueError):
            return default

    @property
    def source(self) -> str:
        v = self._get("source", DEFAULT_SOURCE, str)
        return v if v in SOURCES else DEFAULT_SOURCE

    @source.setter
    def source(self, v: str):
        self.q.setValue("source", v)

    def interval(self, source: str) -> float:
        return self._get(f"interval/{source}", 5.0, float)

    def set_interval(self, source: str, v: float):
        self.q.setValue(f"interval/{source}", float(v))

    @property
    def view(self) -> tuple[float, float, int]:
        if not self.remember_view:
            return DEFAULT_VIEW
        lat = self._get("view/lat", DEFAULT_VIEW[0], float)
        lon = self._get("view/lon", DEFAULT_VIEW[1], float)
        zoom = self._get("view/zoom", DEFAULT_VIEW[2], int)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 2 <= zoom <= 18):
            return DEFAULT_VIEW
        return lat, lon, zoom

    @view.setter
    def view(self, v):
        if not self.remember_view:
            return
        lat, lon, zoom = v
        self.q.setValue("view/lat", float(lat))
        self.q.setValue("view/lon", float(lon))
        self.q.setValue("view/zoom", int(zoom))

    # ------------------------------------------------------------ display
    STYLES = ("map", "radar")
    if sys.platform == "win32":  # Windows has window transparency only without a title bar
        RADAR_BACKGROUNDS = ("dark", "black")
    else:
        RADAR_BACKGROUNDS = ("dark", "black", "transparent")

    @property
    def style(self) -> str:
        v = self._get("display/style", "map", str)
        return v if v in self.STYLES else "map"

    @style.setter
    def style(self, v: str):
        self.q.setValue("display/style", v if v in self.STYLES else "map")

    @property
    def radar_background(self) -> str:
        v = self._get("display/radar_background", "dark", str)
        return v if v in self.RADAR_BACKGROUNDS else "dark"

    @radar_background.setter
    def radar_background(self, v: str):
        self.q.setValue("display/radar_background", v if v in self.RADAR_BACKGROUNDS else "dark")

    @property
    def range_rings(self) -> bool:
        return self.q.value("display/range_rings", True, bool)

    @range_rings.setter
    def range_rings(self, v: bool):
        self.q.setValue("display/range_rings", bool(v))

    @property
    def round_screen(self) -> bool:
        """Round display: no toolbar/status bar, everything inside the inscribed circle."""
        return self.q.value("display/round", False, bool)

    @round_screen.setter
    def round_screen(self, v: bool):
        self.q.setValue("display/round", bool(v))

    DETAILS = ("side", "bar", "float")

    @property
    def details(self) -> str:
        """Details panel: "side" (right), "bar" (bottom, edge to edge) or "float" (bottom, inset).
        The round screen ignores it and keeps its own band."""
        v = self._get("display/details", "side", str)
        return v if v in self.DETAILS else "side"

    @details.setter
    def details(self, v: str):
        self.q.setValue("display/details", v if v in self.DETAILS else "side")

    @property
    def animations(self) -> bool:
        """Short transitions (Settings tabs, details panel, selection ring). Off for slow
        hardware such as a Raspberry Pi in software rendering."""
        return self.q.value("display/animations", True, bool)

    @animations.setter
    def animations(self, v: bool):
        self.q.setValue("display/animations", bool(v))

    @property
    def photo_source(self) -> str:
        """Aircraft photos: "off" (default; a lookup names the selected aircraft to the
        provider), "airport-data" or "planespotters"."""
        from squawk.sources.photos import PHOTO_CHOICES
        v = self._get("privacy/photos", "off", str)
        return v if v in PHOTO_CHOICES else "off"

    @photo_source.setter
    def photo_source(self, v: str):
        from squawk.sources.photos import PHOTO_CHOICES
        self.q.setValue("privacy/photos", v if v in PHOTO_CHOICES else "off")

    @property
    def display(self) -> dict:
        """What the page needs: passed to App.init / App.setStyle."""
        return {"style": self.style, "background": self.radar_background,
                "rings": self.range_rings, "round": self.round_screen, "motion": self.animations,
                "details": self.details}

    # ------------------------------------------------------------ Overwatch
    # Pin + radius: the closest aircraft inside the circle gets tracked. The exact pin stays in
    # this file; area queries only ever use the blurred coarse_query() of it.
    @property
    def overwatch_on(self) -> bool:
        return self.q.value("overwatch/enabled", False, bool)

    @overwatch_on.setter
    def overwatch_on(self, v: bool):
        self.q.setValue("overwatch/enabled", bool(v))

    @property
    def overwatch_pin(self) -> tuple[float, float] | None:
        lat = self._get("overwatch/lat", None, float)
        lon = self._get("overwatch/lon", None, float)
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            return None
        return lat, lon

    @overwatch_pin.setter
    def overwatch_pin(self, v):
        if v is None:
            self.q.remove("overwatch/lat")
            self.q.remove("overwatch/lon")
        else:
            self.q.setValue("overwatch/lat", float(v[0]))
            self.q.setValue("overwatch/lon", float(v[1]))

    @property
    def overwatch_radius(self) -> int:
        return max(1, min(250, self._get("overwatch/radius_nm", 25, int)))

    @overwatch_radius.setter
    def overwatch_radius(self, v: int):
        self.q.setValue("overwatch/radius_nm", max(1, min(250, int(v))))

    @property
    def overwatch_zoom(self) -> int:
        return max(8, min(15, self._get("overwatch/zoom", 11, int)))

    @overwatch_zoom.setter
    def overwatch_zoom(self, v: int):
        self.q.setValue("overwatch/zoom", max(8, min(15, int(v))))

    @property
    def overwatch_history(self) -> bool:
        """Load flight history (2 adsb.lol requests) when Overwatch picks an aircraft."""
        return self.q.value("overwatch/history", False, bool)

    @overwatch_history.setter
    def overwatch_history(self, v: bool):
        self.q.setValue("overwatch/history", bool(v))

    @property
    def overwatch_centered(self) -> bool:
        """Keep the watch circle centred; the tracked aircraft is selected but not zoomed to."""
        return self.q.value("overwatch/centered", False, bool)

    @overwatch_centered.setter
    def overwatch_centered(self, v: bool):
        self.q.setValue("overwatch/centered", bool(v))

    @property
    def overwatch_circles(self) -> list[dict]:
        """Inner circles around the pin: [{name, diameter_km, priority}], at most 4.
        Stored as JSON; anything malformed falls back to the default Overhead circle."""
        raw = self.q.value("overwatch/circles", None)
        if raw is None:
            return [dict(c) for c in OW_DEFAULT_CIRCLES]
        try:
            items = json.loads(str(raw))
            out = []
            for c in items[:OW_MAX_INNER]:
                name = clean_str(c.get("name"), 20)
                d = float(c.get("diameter_km"))
                if name and math.isfinite(d):
                    out.append({"name": name, "diameter_km": round(max(0.1, min(100.0, d)), 1),
                                "priority": c.get("priority") is True})
            return out
        except (ValueError, TypeError, AttributeError, KeyError):
            return [dict(c) for c in OW_DEFAULT_CIRCLES]

    @overwatch_circles.setter
    def overwatch_circles(self, v: list[dict]):
        self.q.setValue("overwatch/circles", json.dumps(v))

    @property
    def overwatch_triggers(self) -> list[str]:
        """Which kinds of aircraft in the watch circle beat the closest one."""
        raw = str(self.q.value("overwatch/triggers", "") or "")
        return [t for t in OW_TRIGGERS if t in raw.split(",")]

    @overwatch_triggers.setter
    def overwatch_triggers(self, v):
        self.q.setValue("overwatch/triggers", ",".join(t for t in OW_TRIGGERS if t in v))

    @property
    def overwatch(self) -> dict:
        """What the page needs: passed to App.setOverwatch. on is False without a pin.
        Inner circles never reach past the watch circle: nothing outside it is fetched."""
        pin, r_nm = self.overwatch_pin, self.overwatch_radius
        circles = [{"name": c["name"], "priority": c["priority"],
                    "radius_m": min(c["diameter_km"] * 500, r_nm * 1852)}
                   for c in self.overwatch_circles]
        return {"on": self.overwatch_on and pin is not None, "pin": pin,
                "radius_nm": r_nm, "zoom": self.overwatch_zoom,
                "centered": self.overwatch_centered,
                "circles": circles, "triggers": self.overwatch_triggers}

    # ------------------------------------------------------------ desktop widget
    # The watch circle as a small round window; passive = a headset icon until an Overwatch
    # trigger is inside the circle.
    @property
    def widget_on(self) -> bool:
        return self.q.value("widget/on", False, bool)

    @widget_on.setter
    def widget_on(self, v: bool):
        self.q.setValue("widget/on", bool(v))

    @property
    def widget_passive(self) -> bool:
        return self.q.value("widget/passive", False, bool)

    @widget_passive.setter
    def widget_passive(self, v: bool):
        self.q.setValue("widget/passive", bool(v))

    @property
    def widget_size(self) -> int:
        return max(160, min(800, self._get("widget/size", 320, int)))

    @widget_size.setter
    def widget_size(self, v: int):
        self.q.setValue("widget/size", max(160, min(800, int(v))))

    def window_pos(self, key: str) -> tuple[int, int] | None:
        """Where the user dragged the widget or icon ("widget", "icon"); X11 and Windows only."""
        try:
            x, y = (int(v) for v in str(self.q.value(f"widget/{key}_pos", "")).split(","))
        except ValueError:
            return None
        return x, y

    def set_window_pos(self, key: str, x: int, y: int):
        self.q.setValue(f"widget/{key}_pos", f"{int(x)},{int(y)}")

    # ------------------------------------------------------------ secrets
    # Stored in the system keyring when one is available; the INI then only keeps a marker
    # ("keyring/<key> = true"). The keyring is only asked for keys that carry the marker, so a
    # fresh profile never touches (or unlocks) it.
    @property
    def secrets_in_keyring(self) -> bool:
        return self.keyring is not None

    def _secret(self, key: str) -> str:
        if self.q.value(f"keyring/{key}", False, bool) and self.keyring is not None:
            try:
                return self.keyring.get_password(KEYRING_SERVICE, key) or ""
            except Exception as e:
                log.warning("keyring: could not read %s (%s)", key, type(e).__name__)
                return ""
        return self._get(key, "", str)

    def _set_secret(self, key: str, value: str) -> None:
        value = value or ""
        if self.keyring is None and not value and self.q.value(f"keyring/{key}", False, bool):
            return  # keyring unavailable this run: the empty field is not a deliberate delete
        stored = False
        if self.keyring is not None:
            try:
                if value:
                    self.keyring.set_password(KEYRING_SERVICE, key, value)
                    stored = True
                elif self.q.value(f"keyring/{key}", False, bool):
                    self.keyring.delete_password(KEYRING_SERVICE, key)
            except Exception as e:
                log.warning("keyring: could not store %s (%s); using the settings file",
                            key, type(e).__name__)
        if stored:
            self.q.remove(key)  # never leave a plain-text copy behind
            self.q.setValue(f"keyring/{key}", True)
        else:
            self.q.remove(f"keyring/{key}")
            if value:
                self.q.setValue(key, value)
            else:
                self.q.remove(key)

    def _migrate_secrets(self) -> None:
        """Move plain-text secrets from older versions into the keyring."""
        if self.keyring is None:
            return
        moved = False
        for key in SECRET_KEYS:
            v = self._get(key, "", str)
            if v and not self.q.value(f"keyring/{key}", False, bool):
                self._set_secret(key, v)
                moved = True
        if moved:
            self.sync()

    @property
    def opensky_credentials(self) -> tuple[str, str]:
        return self._get("opensky/client_id", "", str), self._secret("opensky/client_secret")

    @opensky_credentials.setter
    def opensky_credentials(self, v):
        self.q.setValue("opensky/client_id", v[0])
        self._set_secret("opensky/client_secret", v[1])
        self.sync()

    @property
    def adsblol_key(self) -> str:
        return self._secret("adsblol/api_key")

    @adsblol_key.setter
    def adsblol_key(self, v: str):
        self._set_secret("adsblol/api_key", v)
        self.sync()

    # ------------------------------------------------------------ privacy / network
    @property
    def remember_view(self) -> bool:
        return self.q.value("privacy/remember_view", True, bool)

    @remember_view.setter
    def remember_view(self, v: bool):
        self.q.setValue("privacy/remember_view", bool(v))
        if not v:
            for k in ("view/lat", "view/lon", "view/zoom"):
                self.q.remove(k)

    @property
    def proxy(self) -> str:
        return self._get("network/proxy", "", str).strip()

    @proxy.setter
    def proxy(self, v: str):
        if v:
            self.q.setValue("network/proxy", v.strip())
        else:
            self.q.remove("network/proxy")

    @property
    def geometry(self):
        return self.q.value("window/geometry")

    @geometry.setter
    def geometry(self, v):
        self.q.setValue("window/geometry", v)

    def sync(self):
        """Write to disk and keep the file private: it may hold the OpenSky client secret."""
        self.q.sync()
        self._protect()
