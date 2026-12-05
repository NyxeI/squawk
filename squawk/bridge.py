# SPDX-License-Identifier: GPL-3.0-only
"""QWebChannel object: JS -> Python calls. Python -> JS goes through runJavaScript()."""
from __future__ import annotations

import json
import logging
import math
import re

from PySide6.QtCore import QObject, Signal, Slot

log = logging.getLogger(__name__)
HEX_RE = re.compile(r"^~?[0-9a-f]{6}$")
MAX_QUERY = 32


def _finite(x) -> float:
    v = float(x)
    if not math.isfinite(v):
        raise ValueError("not finite")
    return v


class Bridge(QObject):
    jsReady = Signal()
    viewChanged = Signal(dict)  # {lat, lon, zoom, radius_nm, bbox:[s,w,n,e], capped}
    selected = Signal(str, bool)  # hex ("" when deselected), picked by Overwatch
    searchRequested = Signal(str)
    statsChanged = Signal(int)  # aircraft currently on the map
    overwatchPinned = Signal(float, float)  # lat, lon of a right-click on the map
    menuRequested = Signal()  # the ☰ button on a round screen (no toolbar there)

    @Slot()
    def ready(self):
        self.jsReady.emit()

    @Slot(str)
    def onViewChanged(self, payload: str):
        try:
            v = json.loads(payload)
            v = {"lat": _finite(v["lat"]), "lon": _finite(v["lon"]), "zoom": int(v["zoom"]),
                 "radius_nm": _finite(v["radius_nm"]),
                 "bbox": tuple(_finite(x) for x in v["bbox"]), "capped": bool(v.get("capped"))}
            # longitudes may exceed ±180 after panning around the world (worldCopyJump)
            if not (-90 <= v["lat"] <= 90 and abs(v["lon"]) <= 720 and 0 <= v["zoom"] <= 20
                    and 0 <= v["radius_nm"] and len(v["bbox"]) == 4):
                raise ValueError("out of range")
        except (ValueError, KeyError, TypeError, OverflowError) as e:
            log.warning("bad view payload %r: %s", payload, e)
            return
        self.viewChanged.emit(v)

    @Slot(str)
    def placeOverwatch(self, payload: str):
        try:
            p = json.loads(payload)
            lat, lon = _finite(p["lat"]), _finite(p["lng"])
            lon = (lon + 540.0) % 360.0 - 180.0  # wrap after worldCopyJump
            if not -90 <= lat <= 90:
                raise ValueError("out of range")
        except (ValueError, KeyError, TypeError, OverflowError) as e:
            log.warning("bad overwatch pin %r: %s", str(payload)[:80], e)
            return
        self.overwatchPinned.emit(lat, lon)

    @Slot()
    def showMenu(self):
        self.menuRequested.emit()

    @Slot(str)
    def select(self, hex_: str):
        self._select(hex_, False)

    @Slot(str)
    def overwatchSelect(self, hex_: str):
        self._select(hex_, True)

    def _select(self, hex_: str, auto: bool):
        if hex_ == "" or HEX_RE.match(hex_ or ""):
            self.selected.emit(hex_, auto)
        else:
            log.warning("ignoring bad select %r", (hex_ or "")[:20])

    @Slot(str)
    def search(self, query: str):
        self.searchRequested.emit((query or "")[:MAX_QUERY])

    @Slot(int)
    def stats(self, count: int):
        self.statsChanged.emit(count)
