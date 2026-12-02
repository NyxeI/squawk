# SPDX-License-Identifier: GPL-3.0-only
"""Persistent settings in ~/.config/Squawk/Squawk.ini (QSettings, INI format)."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

from PySide6.QtCore import QSettings

from squawk.sources import DEFAULT_SOURCE, SOURCES

DEFAULT_VIEW = (50.0379, 8.5622, 8)  # Frankfurt


class Settings:
    def __init__(self, qsettings: QSettings | None = None):
        self.q = qsettings or self._open()
        self._protect()

    @staticmethod
    def _open() -> QSettings:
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
        lat = self._get("view/lat", DEFAULT_VIEW[0], float)
        lon = self._get("view/lon", DEFAULT_VIEW[1], float)
        zoom = self._get("view/zoom", DEFAULT_VIEW[2], int)
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and 2 <= zoom <= 18):
            return DEFAULT_VIEW
        return lat, lon, zoom

    @view.setter
    def view(self, v):
        lat, lon, zoom = v
        self.q.setValue("view/lat", float(lat))
        self.q.setValue("view/lon", float(lon))
        self.q.setValue("view/zoom", int(zoom))

    # Reserved for Phase 2 (unit toggle, themes); stored so the format stays stable.
    @property
    def units(self) -> str:
        return self._get("units", "imperial", str)

    @property
    def theme(self) -> str:
        return self._get("theme", "light", str)

    @property
    def opensky_credentials(self) -> tuple[str, str]:
        return (self._get("opensky/client_id", "", str),
                self._get("opensky/client_secret", "", str))

    @opensky_credentials.setter
    def opensky_credentials(self, v):
        self.q.setValue("opensky/client_id", v[0])
        self.q.setValue("opensky/client_secret", v[1])
        self.sync()

    @property
    def adsblol_key(self) -> str:
        return self._get("adsblol/api_key", "", str)

    @adsblol_key.setter
    def adsblol_key(self, v: str):
        self.q.setValue("adsblol/api_key", v)
        self.sync()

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
