# SPDX-License-Identifier: GPL-3.0-only
"""QWebChannel object: JS -> Python calls. Python -> JS goes through runJavaScript()."""
from __future__ import annotations

import json
import logging

from PySide6.QtCore import QObject, Signal, Slot

log = logging.getLogger(__name__)


class Bridge(QObject):
    jsReady = Signal()
    viewChanged = Signal(dict)  # {lat, lon, zoom, radius_nm, bbox:[s,w,n,e], capped}
    selected = Signal(str)  # hex, "" when deselected
    searchRequested = Signal(str)
    statsChanged = Signal(int)  # aircraft currently on the map

    @Slot()
    def ready(self):
        self.jsReady.emit()

    @Slot(str)
    def onViewChanged(self, payload: str):
        try:
            v = json.loads(payload)
            v = {"lat": float(v["lat"]), "lon": float(v["lon"]), "zoom": int(v["zoom"]),
                 "radius_nm": float(v["radius_nm"]), "bbox": tuple(float(x) for x in v["bbox"]),
                 "capped": bool(v.get("capped"))}
        except (ValueError, KeyError, TypeError) as e:
            log.warning("bad view payload %r: %s", payload, e)
            return
        self.viewChanged.emit(v)

    @Slot(str)
    def select(self, hex_: str):
        self.selected.emit(hex_)

    @Slot(str)
    def search(self, query: str):
        self.searchRequested.emit(query)

    @Slot(int)
    def stats(self, count: int):
        self.statsChanged.emit(count)
