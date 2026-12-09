# SPDX-License-Identifier: GPL-3.0-only
"""Main window, toolbar, status bar and the poller."""
from __future__ import annotations

import argparse
import functools
import json
import logging
import math
import os
import sys
import time
import zlib
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QObject, QParallelAnimationGroup, QPoint, QPropertyAnimation,
                            QRect, QRunnable, QThreadPool, QTimer, QUrl, Qt, Signal)
from PySide6.QtGui import QDesktopServices, QFontDatabase, QIcon, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QAbstractSpinBox, QApplication, QCheckBox, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFormLayout, QFrame,
                               QGraphicsOpacityEffect, QGridLayout, QLabel, QLineEdit, QMainWindow,
                               QMenu, QScrollArea, QSizePolicy, QSpinBox, QTabBar, QTabWidget,
                               QToolBar, QVBoxLayout, QWidget)

from squawk import USER_AGENT, __version__
from squawk.backoff import Backoff, quota_interval
from squawk.bridge import Bridge
from squawk.settings import OW_MAX_INNER, Settings, profile_dir
from squawk.sources import SOURCES, Source, SourceError, make_source
from squawk.sources.base import PROXY, chromium_proxy_flag, coarse_query, validate_proxy
from squawk.sources.mock import MockSource
from squawk.sources.photos import PROVIDERS as PHOTO_PROVIDERS, MockPhotos
from squawk.sources.routes import MockRoutes, RouteLookup, is_route_callsign, route_plausible
from squawk.webscheme import HOME, SCHEME, WebSchemeHandler, is_home, register_scheme

log = logging.getLogger("squawk")
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ICON = ROOT / "packaging" / "squawk.svg"
ARROWS = Path(__file__).resolve().parent / "icons"  # spinbox/combo chevrons: QSS takes no data: URLs


# Colour tokens shared with web/style.css (details panel, overlays). Grayscale in both looks:
# colour on screen belongs to the map and the scope, not to the controls.
INK, RULE, TEXT, ACCENT, ALERT, RAISE, MID = range(7)
TOKENS = ("#0b0c0d", "#3a3d40", "#ffffff", "#ffffff", "#ff4a4a", "#26292c", "#9aa1a8")


@functools.cache
def mono_family() -> str:
    """The panel's JetBrains Mono (bundled as WOFF2); the system monospace where Qt can't read it."""
    fams = [f for n in ("Regular", "Bold")
            for f in QFontDatabase.applicationFontFamilies(
                QFontDatabase.addApplicationFont(str(WEB / "fonts" / f"JetBrainsMono-{n}.woff2")))]
    if not fams:
        log.debug("JetBrains Mono not loadable here, using the system monospace")
        return QFontDatabase.systemFont(QFontDatabase.FixedFont).family()
    return fams[0]


def overlay_style(w: QWidget, px: int = 12):
    """Settings dialog and the round-screen menu: same look as the page's overlays."""
    t = TOKENS
    for lab in w.findChildren(QLabel):  # rich-text links ignore QSS colours
        lab.setText(lab.text().replace("<a href", f"<a style='color: {t[TEXT]}' href"))
    # The font as QSS, not setFont(): only QSS reaches pop-ups (submenus, combo box lists).
    w.setStyleSheet(w.styleSheet() + _qss(t) + f"""
        QWidget {{ font: {px}px "{mono_family()}"; }}
        QDialog, QMenu, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t[INK]}; }}
        QMenu {{ border: 1px solid {t[RULE]}; }}
        QMenu::item:selected {{ background: {t[RAISE]}; }}
        QLabel[note="true"] {{ color: {t[MID]}; }}
        QCheckBox:focus {{ background: {t[RAISE]}; }}
        QTabWidget::pane {{ border: none; border-top: 1px solid {t[RULE]}; }}
        QTabBar::tab {{ background: transparent; color: {t[MID]}; padding: 6px 12px 5px;
                        border: none; border-bottom: 2px solid transparent; }}
        QTabBar::tab:hover, QTabBar::tab:selected {{ color: {t[TEXT]}; }}
        QTabBar::tab:focus {{ background: {t[RAISE]}; }}""")


def _qss(t) -> str:
    """Colours as QSS: once a widget has a stylesheet, Qt ignores palettes set on its parents."""
    return f"""
        QWidget {{ color: {t[TEXT]}; selection-background-color: {t[ACCENT]};
                   selection-color: {t[INK]}; }}
        QLabel, QCheckBox {{ background: transparent; }}
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPushButton {{
            background: {t[INK]}; border: 1px solid {t[RULE]}; border-radius: 0; padding: 2px 5px; }}
        QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
        QPushButton:hover, QPushButton:focus {{ border-color: {t[TEXT]}; }}
        QPushButton:default {{ border-color: {t[ACCENT]}; }}
        /* A plain list, painted opaque down to its window: desktop styles (Kvantum, Breeze) draw
           menu-like combo pop-ups in their own colours, translucent and blurred. */
        QComboBox {{ combobox-popup: 0; }}
        QComboBoxPrivateContainer {{ background: {t[INK]}; border: 1px solid {t[RULE]}; }}
        QComboBox QAbstractItemView {{ background: {t[INK]}; border: none; outline: none;
            selection-background-color: {t[RAISE]}; selection-color: {t[TEXT]}; }}
        QComboBox QAbstractItemView::item {{ padding: 4px 6px; }}
        QComboBox QAbstractItemView::item:selected {{ background: {t[RAISE]}; color: {t[TEXT]}; }}
        QAbstractSpinBox {{ padding-right: 18px; }}
        QAbstractSpinBox, QComboBox {{ max-height: 18px; }}  /* content box: 24 px like a line edit */
        QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 16px; border: none;
            border-left: 1px solid {t[RULE]}; subcontrol-origin: border; }}
        QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
        QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
        QAbstractSpinBox::up-arrow {{ image: url({(ARROWS / "up.svg").as_posix()}); width: 8px; }}
        QAbstractSpinBox::down-arrow, QComboBox::down-arrow {{
            image: url({(ARROWS / "down.svg").as_posix()}); width: 8px; }}
        QComboBox::drop-down {{ border: none; width: 18px; }}
        QCheckBox::indicator {{ width: 11px; height: 11px; border: 1px solid {t[TEXT]};
                                background: {t[INK]}; }}
        QCheckBox::indicator:checked {{ background: {t[ACCENT]}; border-color: {t[ACCENT]}; }}
        QCheckBox::indicator:disabled {{ border-color: {t[RULE]}; }}
        QScrollBar:vertical {{ background: {t[INK]}; width: 10px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {t[RULE]}; min-height: 24px; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
            height: 0; background: none; }}

        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QLabel:disabled,
        QCheckBox:disabled {{ color: {t[RULE]}; }}"""


def chrome_qss(radar: bool) -> str:
    """Toolbar: a clear on-state for Radar view / Overwatch; in radar view also the dark chrome.
    The on-state names both colours, so a light or dark desktop theme can't make it unreadable."""
    t = TOKENS
    qss = f"""QToolButton {{ border: 1px solid transparent; padding: 3px 7px; }}
              QToolButton:hover {{ border-color: {t[RULE]}; }}
              QToolButton:checked {{ border-color: {t[MID]}; background: {t[RULE]}; color: {t[TEXT]}; }}"""
    if radar:
        qss += _qss(t) + f"""QToolBar, QStatusBar {{ background: {t[INK]}; border: none; }}
                   QToolBar {{ border-bottom: 1px solid {t[RULE]}; }}
                   QStatusBar {{ border-top: 1px solid {t[RULE]}; }}"""
    return qss


def area_query(view: dict, overwatch: dict):
    """The blurred area to fetch: the Overwatch circle while it is on (the view then follows
    one aircraft and would miss others entering the circle), otherwise the view."""
    if overwatch["on"]:
        lat, lon = overwatch["pin"]
        return coarse_query(lat, lon, float(overwatch["radius_nm"]))
    return coarse_query(view["lat"], view["lon"], min(view["radius_nm"], 250.0))


# Zoomed out past the 250 nm the area APIs return, the map shows a sample of a world snapshot.
WORLD_INTERVAL_S = 60  # 4 OpenSky credits each; WIDE_STALE_MS in web/app.js allows for it
CELL_PX = 40  # at most one aircraft per screen cell this size


def thin_world(aircraft: list, view: dict, keep=(), age: float = 0.0) -> list:
    """A Flightradar24-style sample for a zoomed-out view: airborne aircraft inside the view's
    bounds, at most one per CELL_PX screen cell. The grid is fixed to the world and a cell's pick
    is the lowest hash of its hex, so pans and refreshes keep the same aircraft. Emergencies in
    view and the hexes in `keep` (the selected aircraft) always stay. `age` (of the snapshot) is
    added to seen_s, so a snapshot sent again doesn't look fresh."""
    s, w, n, e = view["bounds"]
    per_world = 256 * 2 ** view["zoom"] / CELL_PX  # cells across the Web Mercator world
    out, best = [], {}
    for a in aircraft:
        lon = a["lon"] if e - w >= 360 else w + (a["lon"] - w) % 360  # bounds can pass ±180
        inside = s <= a["lat"] <= n and lon <= e
        if a["hex"] in keep or (inside and a["emergency"]):
            out.append(a)
        elif inside and not a["on_ground"]:
            lat = math.radians(max(-85.0, min(85.0, a["lat"])))
            cell = (int((a["lon"] + 180) / 360 * per_world),
                    int((1 - math.asinh(math.tan(lat)) / math.pi) / 2 * per_world))
            h = zlib.crc32(a["hex"].encode())
            if cell not in best or h < best[cell][0]:
                best[cell] = (h, a)
    out += [a for _, a in best.values()]
    return [dict(a, seen_s=a["seen_s"] + age) for a in out] if age else out


# ---------------------------------------------------------------- background jobs
class _JobSignals(QObject):
    done = Signal(object)
    failed = Signal(object)


class Job(QRunnable):
    """Runs fn() on the thread pool; results arrive on the main thread via queued signals."""

    def __init__(self, fn):
        super().__init__()
        self.fn = fn
        self.signals = _JobSignals()

    def run(self):
        try:
            result = self.fn()
        except SourceError as e:
            self._emit(self.signals.failed, e)
        except Exception as e:  # never let a worker die silently
            log.exception("worker failed")
            self._emit(self.signals.failed, SourceError(f"{type(e).__name__}: {e}"))
        else:
            self._emit(self.signals.done, result)

    @staticmethod
    def _emit(signal, value):
        try:
            signal.emit(value)
        except RuntimeError:  # window already closed while the request was running
            pass


# ---------------------------------------------------------------- web page
class Page(QWebEnginePage):
    """The map page. Only squawk://app/index.html may load in the main frame: the page has
    the QWebChannel bridge, so remote content must never replace it. Clicked links (e.g. the
    map attribution) open in the system browser instead."""

    def __init__(self, profile, parent=None):
        super().__init__(profile, parent)
        self.js_errors: list[str] = []
        self.home = HOME
        # Geolocation, camera, notifications, …: the map never asks, so always refuse.
        if hasattr(self, "permissionRequested"):  # Qt 6.8+
            self.permissionRequested.connect(lambda perm: perm.deny())
        else:  # Qt < 6.8 (e.g. the newest aarch64 wheel for Raspberry Pi OS bullseye is 6.7)
            self.featurePermissionRequested.connect(lambda origin, feature: self.setFeaturePermission(
                origin, feature, QWebEnginePage.PermissionPolicy.PermissionDeniedByUser))

    def acceptNavigationRequest(self, url, nav_type, is_main_frame):
        if not is_main_frame:
            return False  # the map uses no iframes
        if is_home(url):
            return True
        if nav_type == QWebEnginePage.NavigationType.NavigationTypeLinkClicked \
                and url.scheme() in ("http", "https"):
            QDesktopServices.openUrl(url)
        return False

    def createWindow(self, _type):
        return None  # target=_blank links are handled via acceptNavigationRequest / ignored

    def javaScriptConsoleMessage(self, level, message, line, source):
        text = f"{Path(source).name or source}:{line}: {message}"
        if level == QWebEnginePage.JavaScriptConsoleMessageLevel.ErrorMessageLevel:
            self.js_errors.append(text)
            log.error("JS %s", text)
        else:
            log.debug("JS %s", text)


# ---------------------------------------------------------------- settings dialog
MOTION_MS = 220  # = the move duration in web/style.css ("motion" section)


def _ease(target, prop: bytes, start, end, ms: int) -> QPropertyAnimation:
    return QPropertyAnimation(target, prop, startValue=start, endValue=end, duration=ms,
                              easingCurve=QEasingCurve.OutCubic)


class _TabBar(QTabBar):
    """The selected tab's underline (the 2 px border slot from overlay_style) glides to the new tab."""

    def __init__(self, ms: int):
        super().__init__()
        self.setDrawBase(False)  # as on QTabWidget's own bar; with it, a line ran along the top
        self.ms = ms
        self.line = QFrame(self)
        self.line.setStyleSheet(f"background: {TOKENS[TEXT]}")
        self.anim = None
        self.currentChanged.connect(self._glide)

    def target(self) -> QRect:
        r = self.tabRect(self.currentIndex())
        return QRect(r.left(), r.bottom() - 1, r.width(), 2)

    def _glide(self):
        if self.anim:
            self.anim.stop()
        self.anim = _ease(self.line, b"geometry", self.line.geometry(), self.target(), self.ms)
        self.anim.start()

    def resizeEvent(self, e):  # the tabs moved (window resized, font set): follow at once
        super().resizeEvent(e)
        if self.anim:
            self.anim.stop()
        self.line.setGeometry(self.target())


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Squawk settings")
        self.ms = MOTION_MS if settings.animations else 0
        self.tabs = QTabWidget()
        self.tabs.setTabBar(_TabBar(self.ms))
        outer = QVBoxLayout(self)
        outer.addWidget(self.tabs)

        def page(title):
            # Each tab scrolls on its own: on a 480 px round screen, Overwatch is taller than that.
            body = QWidget()
            form = QFormLayout(body)
            form.setContentsMargins(2, 14, 14, 8)  # right: keeps the controls clear of the scrollbar
            form.setHorizontalSpacing(16)
            form.setVerticalSpacing(12)
            form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(body)
            self.tabs.addTab(scroll, title)
            return form

        def note(text):  # the "why" under a control, dimmed by overlay_style()
            lab = QLabel(text, wordWrap=True, openExternalLinks=True)
            lab.setProperty("note", True)
            return lab

        def with_note(widget, text):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(3)
            v.addWidget(widget)
            v.addWidget(note(text))
            return box

        def grid():
            box = QWidget()
            g = QGridLayout(box)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(12)
            return box, g

        # ---- Display
        form = page("Display")
        self.style = QComboBox()
        self.style.addItem("Map", "map")
        self.style.addItem("Radar scope", "radar")
        self.style.setCurrentIndex(self.style.findData(settings.style))
        form.addRow("Look", self.style)
        self.background = QComboBox()
        self.background.addItem("Dark map", "dark")
        self.background.addItem("Black (coastlines only)", "black")
        self.background.setCurrentIndex(self.background.findData(settings.radar_background))
        form.addRow("Radar background", self.background)
        self.rings = QCheckBox("Show", checked=settings.range_rings)
        form.addRow("Range rings", with_note(
            self.rings, "Around the nearest air traffic control centre; radar look only."))
        self.details = QComboBox()
        self.details.addItem("Side panel", "side")
        self.details.addItem("Bottom bar, full width", "bar")
        self.details.addItem("Bottom bar, floating", "float")
        self.details.setCurrentIndex(self.details.findData(settings.details))
        form.addRow("Details panel", self.details)
        self.round = QCheckBox("On", checked=settings.round_screen)
        form.addRow("Round screen", with_note(
            self.round, "No toolbar or status bar; the ☰ button opens the menu."))
        self.animations = QCheckBox("On", checked=settings.animations)
        form.addRow("Animations", with_note(
            self.animations, "Turn off on slow hardware, e.g. a Raspberry Pi."))

        # ---- Overwatch
        form = page("Overwatch")
        form.addRow(note("Ctrl+O starts Overwatch. Right-click the map to place the pin."))
        self.ow_radius = QSpinBox(suffix=" nm", minimum=1, maximum=250)
        self.ow_radius.setValue(settings.overwatch_radius)
        form.addRow("Watch radius", self.ow_radius)
        self.ow_zoom = QSpinBox(minimum=8, maximum=15)
        self.ow_zoom.setValue(settings.overwatch_zoom)
        form.addRow("Tracking zoom", self.ow_zoom)
        self.ow_centered = QCheckBox("Centred", checked=settings.overwatch_centered)
        self.ow_zoom.setEnabled(not settings.overwatch_centered)
        self.ow_centered.toggled.connect(lambda on: self.ow_zoom.setEnabled(not on))
        form.addRow("View", with_note(
            self.ow_centered, "Keep the pin centred: no zoom, no following."))
        self.ow_history = QCheckBox("Load", checked=settings.overwatch_history)
        form.addRow("Flight history", with_note(
            self.ow_history, "For the tracked aircraft; 2 adsb.lol requests per new aircraft."))
        box, g = grid()
        self.ow_triggers = {}
        for i, (key, text, tip) in enumerate((
                ("military", "Military", "Flagged as military by the data source"),
                ("fastjet", "Fast jet", "ADS-B category A6: high performance (> 5 g, > 400 kt)"),
                ("supersonic", "Supersonic", "Mach 1 or more (not reported by OpenSky)"),
                ("emergency", "Emergency", "Squawk 7500 / 7600 / 7700 or emergency status"))):
            cb = QCheckBox(text, toolTip=tip, checked=key in settings.overwatch_triggers)
            self.ow_triggers[key] = cb
            g.addWidget(cb, i // 2, i % 2)
        g.setColumnStretch(2, 1)  # two compact columns, not spread over the whole width
        form.addRow("Track first", with_note(box, "Tracked instead of the closest aircraft."))
        box, g = grid()
        g.setColumnStretch(0, 1)
        heads = [note(text) for text in ("Name", "Diameter", "Priority")]
        for col, head in enumerate(heads):
            g.addWidget(head, 0, col)
        self.ow_circles = []
        circles = settings.overwatch_circles
        for i in range(OW_MAX_INNER):
            c = circles[i] if i < len(circles) else {"name": "", "diameter_km": 1.0, "priority": False}
            name = QLineEdit(c["name"], maxLength=20, accessibleName="Name")
            diam = QDoubleSpinBox(suffix=" km", decimals=1, minimum=0.1, maximum=100.0,
                                  singleStep=0.5, value=c["diameter_km"], accessibleName="Diameter")
            prio = QCheckBox(checked=c["priority"], accessibleName="Priority")
            for col, wdg in enumerate((name, diam, prio)):
                g.addWidget(wdg, i + 1, col)
            self.ow_circles.append((name, diam, prio))
        form.addRow("Inner circles", with_note(
            box, "Listed in the Overwatch line, at any altitude. Clear a name to remove the "
                 "circle; priority circles are tracked before anything else."))
        self.ow_clear = QCheckBox("Clear the pin")
        has_pin = settings.overwatch_pin is not None
        self.ow_clear.setEnabled(has_pin)
        form.addRow("Pin", with_note(
            self.ow_clear, ("" if has_pin else "No pin placed yet. ") +
            "The pin is stored only on this computer; servers only see the usual blurred area "
            "around it."))

        # ---- API keys
        form = page("API keys")
        self.lolkey = QLineEdit(settings.adsblol_key, echoMode=QLineEdit.Password)
        form.addRow("adsb.lol key", with_note(
            self.lolkey, "Optional. Without a key adsb.lol allows 500 requests a day per IP. "
                         "Free keys: <a href='https://www.adsb.lol/docs/'>adsb.lol/docs</a>"))
        cid, secret = settings.opensky_credentials
        self.cid = QLineEdit(cid)
        self.secret = QLineEdit(secret, echoMode=QLineEdit.Password)
        form.addRow("OpenSky client ID", self.cid)
        form.addRow("OpenSky secret", with_note(
            self.secret, "Optional. Leave both empty to use OpenSky anonymously."))
        if settings.secrets_in_keyring:
            where = "🔒 Keys and secrets are stored in your system keyring."
        else:
            if sys.platform == "win32":
                how = "Run pip install keyring to keep them in Windows Credential Manager instead."
            else:
                how = ("Install python-keyring (or pip install keyring) to keep them in your "
                       "system keyring instead.")
            where = ("⚠ Keys and secrets are stored in <b>plain text</b> in "
                     f"{settings.q.fileName()} (readable only by you). " + how)
        form.addRow(QLabel(where, wordWrap=True))

        # ---- Privacy
        form = page("Privacy")
        self.privacy_tab = self.tabs.count() - 1
        self.proxy = QLineEdit(settings.proxy, placeholderText="socks5h://127.0.0.1:9050 (Tor)")
        form.addRow("Proxy", with_note(
            self.proxy, "Empty: connect directly. All API requests and map tiles go through the "
                        "proxy; if it is down, Squawk shows an error rather than connecting "
                        "directly. Takes effect after a restart."))
        self.photos = QComboBox()
        self.photos.addItem("Off", "off")
        self.photos.addItem("airport-data.com", "airport-data")
        self.photos.addItem("Planespotters.net", "planespotters")
        self.photos.setCurrentIndex(self.photos.findData(settings.photo_source))
        form.addRow("Aircraft photos", with_note(
            self.photos, "A photo lookup tells the provider which aircraft you selected. "
                         "Planespotters only answers apps that name a contact, so its requests "
                         "carry the project's GitHub URL; all other requests don't."))
        self.remember = QCheckBox("Remember between launches", checked=settings.remember_view)
        form.addRow("Map position", self.remember)

        # Combos and spin boxes at their own width: a 250 nm field doesn't need 500 px
        for wdg in self.findChildren(QWidget):
            if isinstance(wdg, (QComboBox, QAbstractSpinBox)):
                wdg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.tab, self.tab_anim = 0, None
        self.tabs.currentChanged.connect(self._tab_in)  # after the pages: building them doesn't animate
        # Opens on the first field; Tab still reaches the tab bar, clicks don't leave it focused
        self.tabs.tabBar().setFocusPolicy(Qt.TabFocus)
        self.style.setFocus()
        self.error = QLabel(wordWrap=True)  # outside the tabs: a proxy error is never hidden
        self.error.setStyleSheet(f"color: {TOKENS[ALERT]}")
        self.error.hide()
        outer.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._check_and_accept)
        bb.rejected.connect(self.reject)
        for b in bb.buttons():
            b.setIcon(QIcon())  # flat text buttons, like the page's overlays
        outer.addWidget(bb)
        self.resize(720, 720)
        overlay_style(self)
        # Labels line up with the first line of their control: checkboxes as tall as a text
        # field, and labels capped at that (in a row with a note, QFormLayout gives a label
        # 7/4 of its own height and centres the text in it).
        line = self.lolkey.sizeHint().height()  # after overlay_style(): the styled height
        for wdg in self.findChildren(QCheckBox) + heads:
            wdg.setMinimumHeight(line)
        for f in self.findChildren(QFormLayout):
            for r in range(f.rowCount()):
                if (it := f.itemAt(r, QFormLayout.LabelRole)) and it.widget():
                    it.widget().setMaximumHeight(line)

    def _tab_in(self, i: int):
        """The new tab slides 16 px in from the side it lies on and fades in."""
        step, self.tab = (16 if i > self.tab else -16), i
        if self.tab_anim:  # a quick second click: finish the last one first
            self.tab_anim.setCurrentTime(self.tab_anim.totalDuration())
        if not self.ms:
            return
        page = self.tabs.widget(i)
        fx = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(fx)
        g = self.tab_anim = QParallelAnimationGroup(self)
        g.addAnimation(_ease(fx, b"opacity", 0.0, 1.0, self.ms))
        g.addAnimation(_ease(page, b"pos", page.pos() + QPoint(step, 0), page.pos(), self.ms))

        def done():  # no effect left: text stays crisp and nothing is cached as a pixmap
            page.setGraphicsEffect(None)
            self.tab_anim = None
        g.finished.connect(done)
        g.start()

    def _check_and_accept(self):
        url = self.proxy.text().strip()
        if url:
            try:
                validate_proxy(url)
            except ValueError as e:
                self.error.setText(str(e))
                self.error.show()
                self.tabs.setCurrentIndex(self.privacy_tab)
                self.proxy.setFocus()
                return
        self.accept()

    def proxy_url(self):
        return self.proxy.text().strip()

    def credentials(self):
        return self.cid.text().strip(), self.secret.text().strip()

    def adsblol_key(self):
        return self.lolkey.text().strip()


# ---------------------------------------------------------------- main window
class MainWindow(QMainWindow):
    def __init__(self, args):
        super().__init__()
        self.args = args
        self.settings = Settings()
        self.mock = args.mock
        self.setWindowTitle("Squawk")
        if ICON.exists():
            self.setWindowIcon(QIcon(str(ICON)))

        self.pool = QThreadPool.globalInstance()
        self._jobs: set[Job] = set()
        self.backoff = Backoff(cap_s=60.0)
        self.view: dict | None = None
        self.world: tuple[float, list] | None = None  # (fetched_at, aircraft) for zoomed-out views
        self._world_src: Source | None = None
        self.selected = ""  # hex shown in the details panel
        self.js_ready = False
        self.in_flight = False
        self.pending = False
        self.gen = 0  # bumps on source switch so stale results are dropped
        self.last_start = float("-inf")
        self.last_update: float | None = None
        self.next_at: float | None = None
        self.error: str | None = None
        self.count = 0
        self.history: dict[str, tuple[float, list]] = {}  # hex -> (fetched_at, points)
        self.known: dict[str, dict] = {}  # hex -> latest aircraft dict (area + search results)
        self.known_at: dict[str, float] = {}  # hex -> when a fetch or search last returned it
        self.routes = MockRoutes() if self.mock else RouteLookup()
        self.route_cache: dict[str, tuple[float, dict | None]] = {}  # callsign -> (at, route)
        self.photo_providers: dict = {}  # key -> provider (one rate limiter each)
        self.photo_cache: dict[tuple[str, str], tuple[float, dict | None]] = {}  # (provider, hex)
        self.source: Source = self._create_source(self.settings.source)

        self._build_ui()
        self._build_web()
        self._apply_display()  # toolbar/status bar hidden on a round screen (page not loaded yet)

        self.poll_timer = QTimer(self, singleShot=True, timeout=self.request_fetch)
        self.status_timer = QTimer(self, interval=1000, timeout=self._update_status)
        self.status_timer.start()
        self._update_status()

        if args.smoke_test:
            QTimer.singleShot(int(args.smoke_test * 1000), self._finish_smoke_test)

    # ------------------------------------------------------------ setup
    def _create_source(self, key: str) -> Source:
        if self.mock:
            return MockSource(count=self.args.mock_count, outage=self.args.mock_outage)
        return make_source(key, *self.settings.opensky_credentials,
                           adsblol_key=self.settings.adsblol_key)

    def _build_ui(self):
        tb = self.toolbar = QToolBar("Main", self, movable=False)
        self.addToolBar(tb)
        tb.addWidget(QLabel(" Source "))
        self.source_box = QComboBox()
        if self.mock:
            self.source_box.addItem(MockSource.name, "mock")
            self.source_box.setEnabled(False)
        else:
            for key, name in SOURCES.items():
                self.source_box.addItem(name, key)
            self.source_box.setCurrentIndex(self.source_box.findData(self.source.key))
        self.source_box.currentIndexChanged.connect(self._on_source_changed)
        tb.addWidget(self.source_box)

        tb.addWidget(QLabel("  Refresh "))
        self.interval_box = QSpinBox(suffix=" s", maximum=600)
        self.interval_box.setToolTip("Refresh interval")
        tb.addWidget(self.interval_box)
        self._sync_interval_box()
        self.interval_box.valueChanged.connect(self._on_interval_changed)

        tb.addWidget(QLabel("  "))
        self.search_box = QLineEdit(placeholderText="Callsign, registration or ICAO hex",
                                    clearButtonEnabled=True)
        self.search_box.setMaximumWidth(300)
        self.search_box.returnPressed.connect(lambda: self.search(self.search_box.text()))
        tb.addWidget(self.search_box)

        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        self.radar_action = tb.addAction("Radar view")
        self.radar_action.setCheckable(True)
        self.radar_action.setChecked(self.settings.style == "radar")
        self.radar_action.setShortcut(QKeySequence("Ctrl+R"))
        self.radar_action.setToolTip("Switch between the map and the radar-scope look (Ctrl+R)")
        self.radar_action.toggled.connect(self._on_radar_toggled)
        self.ow_action = tb.addAction("Overwatch")
        self.ow_action.setCheckable(True)
        self.ow_action.setChecked(self.settings.overwatch_on)
        self.ow_action.setShortcut(QKeySequence("Ctrl+O"))
        self.ow_action.setToolTip("Watch the circle around the pin and track the closest "
                                  "aircraft in it (Ctrl+O). Right-click the map to place the pin.")
        self.ow_action.toggled.connect(self._on_overwatch_toggled)
        tb.addAction("Settings…", self._open_settings)
        self.addAction(self.radar_action)  # keep Ctrl+R / Ctrl+O working while the toolbar is hidden
        self.addAction(self.ow_action)

        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label, 1)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self.js("App.deselect()"))
        QShortcut(QKeySequence("Ctrl+F"), self, activated=self.search_box.setFocus)

        geo = self.settings.geometry
        if geo is None or not self.restoreGeometry(geo):
            self.resize(1280, 800)

    def _build_web(self):
        self.profile = QWebEngineProfile("Squawk", self)  # persistent tile cache
        if (d := profile_dir()) is not None:  # SQUAWK_PROFILE_DIR: throwaway profile
            self.profile.setPersistentStoragePath(str(d / "data"))
            self.profile.setCachePath(str(d / "cache"))
        self.profile.setHttpUserAgent(USER_AGENT)
        # No cookies at all (tile servers don't need them), no stored permissions, no spellcheck.
        self.profile.setPersistentCookiesPolicy(QWebEngineProfile.NoPersistentCookies)
        self.profile.cookieStore().setCookieFilter(lambda _req: False)
        self.profile.cookieStore().deleteAllCookies()
        if hasattr(self.profile, "setPersistentPermissionsPolicy"):  # Qt < 6.8 never stores them
            self.profile.setPersistentPermissionsPolicy(
                QWebEngineProfile.PersistentPermissionsPolicy.AskEveryTime)
        self.profile.setSpellCheckEnabled(False)
        self.scheme_handler = WebSchemeHandler(WEB, self)
        self.profile.installUrlSchemeHandler(SCHEME, self.scheme_handler)
        self.page = Page(self.profile, self)
        s = self.page.settings()
        # The page comes from squawk://app/ (only files below web/); it never needs file://.
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessFileUrls, False)
        s.setAttribute(QWebEngineSettings.LocalContentCanAccessRemoteUrls, False)
        # The map needs none of these; each one off is one less way to leak or misuse.
        for attr in ("JavascriptCanOpenWindows", "PluginsEnabled", "LocalStorageEnabled",
                     "DnsPrefetchEnabled", "JavascriptCanAccessClipboard", "NavigateOnDropEnabled",
                     "PdfViewerEnabled", "ScreenCaptureEnabled", "FullScreenSupportEnabled",
                     "AllowGeolocationOnInsecureOrigins", "AllowWindowActivationFromJavaScript"):
            s.setAttribute(getattr(QWebEngineSettings.WebAttribute, attr), False)
        s.setAttribute(QWebEngineSettings.WebAttribute.WebRTCPublicInterfacesOnly, True)
        self.bridge = Bridge(self)
        self.channel = QWebChannel(self.page)
        self.channel.registerObject("bridge", self.bridge)
        self.page.setWebChannel(self.channel)
        self.bridge.jsReady.connect(self._on_js_ready)
        self.bridge.viewChanged.connect(self._on_view_changed)
        self.bridge.searchRequested.connect(self.search)
        self.bridge.statsChanged.connect(self._on_stats)
        self.bridge.selected.connect(self._on_selected)
        self.bridge.overwatchPinned.connect(self._on_overwatch_pinned)
        self.bridge.menuRequested.connect(self._show_menu)
        self.bridge.overwatchCentered.connect(self._on_overwatch_centered)

        self.page.renderProcessTerminated.connect(self._on_renderer_gone)

        self.webview = QWebEngineView(self)
        self.webview.setPage(self.page)
        self.webview.setContextMenuPolicy(Qt.NoContextMenu)
        self.setCentralWidget(self.webview)
        self.webview.load(self.page.home)

    def js(self, code: str):
        if self.js_ready:
            self.page.runJavaScript(code)

    # ------------------------------------------------------------ JS events
    def _on_renderer_gone(self, status, _exit_code):
        """The page's process died (e.g. out of memory on a Pi): load it again. Without this
        the window stays blank while polling goes on. _on_js_ready sets it up as on start."""
        if status == QWebEnginePage.RenderProcessTerminationStatus.NormalTerminationStatus:
            return
        log.error("map page stopped (%s); reloading", status.name)
        self.js_ready = False
        self.webview.load(self.page.home)

    def _on_js_ready(self):
        self.js_ready = True
        v = self.view  # after a reload: where the map was, even with "remember position" off
        lat, lon, zoom = (v["lat"], v["lon"], v["zoom"]) if v else self.settings.view
        cfg = {'center': [lat, lon], 'zoom': zoom, 'version': __version__,
               'display': self.settings.display}
        self.js(f"App.init({json.dumps(cfg)})")
        self._apply_overwatch()

    def _on_view_changed(self, v: dict):
        first, self.view = self.view is None, v
        self.settings.view = (v["lat"], v["lon"], v["zoom"])
        if self.settings.overwatch["on"] and not first:
            return  # the fetch area is the pin's circle; following a plane must not refetch
        self.poll_timer.stop()
        self.request_fetch()

    def _on_stats(self, count: int):
        self.count = count

    # ------------------------------------------------------------ poller
    @property
    def interval(self) -> float:
        """The user's interval, respecting the source minimum."""
        return max(self.source.min_interval, float(self.interval_box.value()))

    @property
    def effective_interval(self) -> float:
        """The interval actually used: stretched so a server-reported quota lasts."""
        q = self.source.quota
        if not q or not q.known:
            return self.interval
        return quota_interval(self.interval, q.remaining, q.seconds_to_reset())

    @property
    def quota_paced(self) -> bool:
        return self.effective_interval > self.interval + 0.5

    def _schedule(self, delay: float):
        self.next_at = time.monotonic() + delay
        self.poll_timer.start(max(0, int(delay * 1000)))

    def request_fetch(self):
        """Fetch the current view now if allowed; otherwise defer. Never queues ticks."""
        if self.view is None:
            return
        if self.in_flight:
            self.pending = True  # refetch once the running one returns
            return
        v = self.view
        wide = v["capped"] and not self.settings.overwatch["on"]
        age = time.monotonic() - self.world[0] if self.world else math.inf
        if wide and age < WORLD_INTERVAL_S:  # served from the snapshot, no request
            self.pending = False
            self._deliver(thin_world(self.world[1], v, {self.selected}, age), wide=True)
            self._schedule(WORLD_INTERVAL_S - age)
            return
        now = time.monotonic()
        spacing = self.source.min_spacing
        if self.quota_paced:  # panning must not burn a scarce quota either
            spacing = max(spacing, min(self.effective_interval, 10.0))
        earliest = self.last_start + spacing
        if self.backoff.active and self.next_at is not None:
            earliest = max(earliest, self.next_at)
        if now < earliest - 0.01:
            self._schedule(earliest - now)
            return

        self.in_flight, self.pending = True, False
        self.last_start = now
        src, gen = self.source, self.gen
        if wide:  # the whole world: no area leaves the machine at all
            job = Job(self.world_source().fetch_world)
        else:  # servers only ever see a blurred area (grid cell), never the exact view
            q = area_query(v, self.settings.overwatch)
            job = Job(lambda: src.fetch_area(*q))
        job.signals.done.connect(lambda r: self._on_fetch_done(gen, r, wide))
        job.signals.failed.connect(lambda e: self._on_fetch_failed(gen, e))
        self._start(job)

    def _start(self, job: Job):
        self._jobs.add(job)
        job.signals.done.connect(lambda *_: self._jobs.discard(job))
        job.signals.failed.connect(lambda *_: self._jobs.discard(job))
        self.pool.start(job)

    def world_source(self) -> Source:
        """Where world snapshots come from: OpenSky, the only free source without the 250 nm cap."""
        if self.source.key in ("opensky", "mock"):
            return self.source
        if self._world_src is None:
            self._world_src = make_source("opensky", *self.settings.opensky_credentials)
        return self._world_src

    def _on_fetch_done(self, gen, aircraft: list, wide: bool = False):
        if gen != self.gen:
            return
        self.in_flight = False
        self.backoff.success()
        if wide:  # request_fetch serves the new snapshot, or the area if zoomed back in meanwhile
            self.world = (time.monotonic(), aircraft)
            self.request_fetch()
            return
        self._deliver(aircraft)
        if self.pending:
            self.request_fetch()
        else:
            self._schedule(self.effective_interval)

    def _deliver(self, aircraft: list, wide: bool = False):
        """Show aircraft on the map. A wide update replaces the whole set on the page."""
        self.error = None
        self.last_update = time.monotonic()
        self._remember(aircraft)
        for h in [h for h, t in self.known_at.items() if self.last_update - t > self.KNOWN_TTL_S]:
            del self.known[h], self.known_at[h]
        payload = {'aircraft': aircraft, 'source': self.source.name, 'wide': wide}
        self.js(f"App.update({json.dumps(payload)})")
        self._update_status()

    # Aircraft stay known as long as the page shows them (PRUNE_AFTER_MS in web/app.js), so a click
    # on one the last fetch didn't return (the area moved) still finds its callsign and position.
    KNOWN_TTL_S = 60

    def _remember(self, aircraft: list):
        now = time.monotonic()
        for a in aircraft:
            self.known[a["hex"]] = a
            self.known_at[a["hex"]] = now

    def _on_fetch_failed(self, gen, e: SourceError):
        if gen != self.gen:
            return
        self.in_flight = False
        self.pending = False
        wait = self.backoff.fail(self.interval, e.retry_after)
        self.error = f"{e.message} — retrying in {_fmt_s(wait)}"
        log.warning(self.error)
        self.js(f"App.setError({json.dumps(e.message)})")
        self._schedule(wait)
        self._update_status()

    # ------------------------------------------------------------ toolbar actions
    def _sync_interval_box(self):
        self.interval_box.blockSignals(True)
        self.interval_box.setMinimum(math.ceil(self.source.min_interval))
        self.interval_box.setValue(max(math.ceil(self.source.min_interval),
                                       round(self.settings.interval(self.source.key))))
        self.interval_box.blockSignals(False)
        self.interval_box.setToolTip(f"Refresh interval (minimum {self.source.min_interval:g} s"
                                     f" for {self.source.name})")
        if self.source.notice:
            self.statusBar().showMessage(self.source.notice, 15000)

    def _on_interval_changed(self, value: int):
        self.settings.set_interval(self.source.key, value)
        if not self.in_flight and not self.backoff.active and self.last_update is not None:
            remaining = self.last_update + self.effective_interval - time.monotonic()
            self._schedule(max(0.0, remaining))

    def _switch_source(self, key: str):
        self.gen += 1
        self._world_src = None  # also runs after a Settings save: picks up new OpenSky credentials
        self.in_flight = self.pending = False
        self.backoff.success()
        self.error = None
        self.last_start = float("-inf")
        self.last_update = None
        self.source = self._create_source(key)
        self._sync_interval_box()
        self.poll_timer.stop()
        self.js("App.setError(null)")
        self.request_fetch()

    def _on_source_changed(self, _index):
        key = self.source_box.currentData()
        if key and key != self.source.key:
            self.settings.source = key
            self._switch_source(key)

    def _apply_display(self):
        self.radar_action.blockSignals(True)
        self.radar_action.setChecked(self.settings.style == "radar")
        self.radar_action.blockSignals(False)
        self.toolbar.setVisible(not self.settings.round_screen)
        self.statusBar().setVisible(not self.settings.round_screen)
        radar = self.settings.style == "radar"
        self.toolbar.setStyleSheet(chrome_qss(radar))
        self.statusBar().setStyleSheet(chrome_qss(radar))
        self.js(f"App.setStyle({json.dumps(self.settings.display)})")

    def _show_menu(self):
        """Round screen: the toolbar's corners are outside the circle, so the page's ☰ button
        opens this menu in the middle instead. Large items for touch."""
        m = QMenu(self)
        m.setAttribute(Qt.WA_DeleteOnClose)
        m.setStyleSheet("QMenu::item { padding: 10px 28px; }")
        overlay_style(m, px=18)
        src = m.addMenu("Source")
        src.setEnabled(self.source_box.isEnabled())
        for i in range(self.source_box.count()):
            a = src.addAction(self.source_box.itemText(i), lambda i=i: self.source_box.setCurrentIndex(i))
            a.setCheckable(True)
            a.setChecked(i == self.source_box.currentIndex())
        m.addAction(self.radar_action)
        m.addAction(self.ow_action)
        m.addAction("Settings…", self._open_settings)
        m.addSeparator()
        m.addAction("Leave round screen mode", self._leave_round)
        m.popup(self.mapToGlobal(QPoint((self.width() - m.sizeHint().width()) // 2, 70)))

    def _leave_round(self):
        self.settings.round_screen = False
        self.settings.sync()
        self._apply_display()

    def _on_radar_toggled(self, on: bool):
        self.settings.style = "radar" if on else "map"
        self.settings.sync()
        self._apply_display()

    def _apply_overwatch(self):
        ow = self.settings.overwatch
        self.ow_action.blockSignals(True)
        self.ow_action.setChecked(self.settings.overwatch_on)  # stays on while waiting for a pin
        self.ow_action.blockSignals(False)
        self.js(f"App.setOverwatch({json.dumps(ow)})")

    def _overwatch_changed(self):
        self.settings.sync()
        self._apply_overwatch()
        self.poll_timer.stop()
        self.request_fetch()  # the fetch area moved

    def _on_overwatch_toggled(self, on: bool):
        if on and self.settings.overwatch_pin is None:
            self.js(f"App.toast({json.dumps('Right-click the map to place the Overwatch pin')})")
        self.settings.overwatch_on = on
        self._overwatch_changed()

    def _on_overwatch_centered(self, on: bool):
        self.settings.overwatch_centered = on
        self.settings.sync()
        self._apply_overwatch()  # same fetch area: no new request

    def _on_overwatch_pinned(self, lat: float, lon: float):
        self.settings.overwatch_pin = (lat, lon)
        self._overwatch_changed()

    def _open_settings(self):
        dlg = SettingsDialog(self.settings, self)
        if self.settings.round_screen:  # fit the square inside the circle; the form scrolls
            side = int(min(self.width(), self.height()) / 1.5)
            dlg.resize(side, side)
            dlg.move(self.geometry().center() - dlg.rect().center())
        if dlg.exec() == QDialog.Accepted:
            self.settings.opensky_credentials = dlg.credentials()
            self.settings.adsblol_key = dlg.adsblol_key()
            self.settings.remember_view = dlg.remember.isChecked()
            self.settings.photo_source = dlg.photos.currentData()
            self.settings.style = dlg.style.currentData()
            self.settings.radar_background = dlg.background.currentData()
            self.settings.range_rings = dlg.rings.isChecked()
            self.settings.round_screen = dlg.round.isChecked()
            self.settings.details = dlg.details.currentData()
            self.settings.animations = dlg.animations.isChecked()
            self.settings.overwatch_radius = dlg.ow_radius.value()
            self.settings.overwatch_zoom = dlg.ow_zoom.value()
            self.settings.overwatch_centered = dlg.ow_centered.isChecked()
            self.settings.overwatch_history = dlg.ow_history.isChecked()
            self.settings.overwatch_triggers = [k for k, cb in dlg.ow_triggers.items() if cb.isChecked()]
            self.settings.overwatch_circles = [
                {"name": n.text().strip(), "diameter_km": d.value(), "priority": p.isChecked()}
                for n, d, p in dlg.ow_circles if n.text().strip()]
            if dlg.ow_clear.isChecked():
                self.settings.overwatch_pin = None
            self._apply_display()
            self._apply_overwatch()
            if dlg.proxy_url() != self.settings.proxy:
                self.settings.proxy = dlg.proxy_url()
                self.statusBar().showMessage("Proxy change takes effect after a restart", 10000)
            self.settings.sync()
            self._switch_source(self.source.key)

    # ------------------------------------------------------------ flight history
    HISTORY_TTL_S = 300

    def _on_selected(self, hex_: str, auto: bool = False):
        self.selected = hex_
        if not hex_:
            return
        self._lookup_route(hex_)
        self._lookup_photo(hex_)
        cached = self.history.get(hex_)
        if cached and time.monotonic() - cached[0] < self.HISTORY_TTL_S:
            self._send_history(hex_, cached[1], None)
            return
        if auto and not self.settings.overwatch_history:  # saves 2 adsb.lol requests per lock-on
            self.js(f"App.setHistory({json.dumps(hex_)}, {{\"off\": true}})")
            return
        self.js(f"App.setHistory({json.dumps(hex_)}, {{\"loading\": true}})")
        src, gen = self.source, self.gen
        job = Job(lambda: src.fetch_trace(hex_))
        job.signals.done.connect(lambda pts: self._on_history(gen, hex_, pts, None))
        job.signals.failed.connect(lambda e: self._on_history(gen, hex_, None, e))
        self._start(job)

    def _on_history(self, gen, hex_, points, err):
        if gen != self.gen:
            return
        if err is None:
            now = time.monotonic()  # drop expired traces, or a kiosk keeps every one it ever fetched
            self.history = {h: v for h, v in self.history.items() if now - v[0] < self.HISTORY_TTL_S}
            self.history[hex_] = (now, points)
        self._send_history(hex_, points, err.message if err else None)

    def _send_history(self, hex_, points, error):
        payload = {"points": points or [], "error": error}
        self.js(f"App.setHistory({json.dumps(hex_)}, {json.dumps(payload)})")

    # ------------------------------------------------------------ aircraft photo
    PHOTO_TTL_S = 6 * 3600  # in memory only
    PHOTO_CACHE_MAX = 40    # thumbnails are up to 1 MB each as data: URLs

    def _photo_provider(self):
        key = self.settings.photo_source
        if key == "off":
            return None
        if self.mock:
            key = "mock"
        if key not in self.photo_providers:
            self.photo_providers[key] = MockPhotos() if key == "mock" else PHOTO_PROVIDERS[key]()
        return self.photo_providers[key]

    def _lookup_photo(self, hex_: str):
        prov = self._photo_provider()
        if prov is None:
            self.js(f"App.setPhoto({json.dumps(hex_)}, {{\"off\": true}})")
            return
        ck = (prov.key, hex_)
        cached = self.photo_cache.get(ck)
        if cached and time.monotonic() - cached[0] < self.PHOTO_TTL_S:
            self._send_photo(hex_, cached[1], None, prov)
            return
        self.js(f"App.setPhoto({json.dumps(hex_)}, {{\"loading\": true}})")
        job = Job(lambda: prov.fetch(hex_))
        job.signals.done.connect(lambda p: self._on_photo(hex_, ck, p, None, prov))
        job.signals.failed.connect(lambda e: self._on_photo(hex_, ck, None, e, prov))
        self._start(job)

    def _on_photo(self, hex_, ck, photo, err, prov):
        if err is None:
            self.photo_cache[ck] = (time.monotonic(), photo)
            while len(self.photo_cache) > self.PHOTO_CACHE_MAX:
                self.photo_cache.pop(next(iter(self.photo_cache)))
        self._send_photo(hex_, photo, err.message if err else None, prov)

    def _send_photo(self, hex_, photo, error, prov):
        payload = {"photo": photo, "error": error, "source": prov.name}
        self.js(f"App.setPhoto({json.dumps(hex_)}, {json.dumps(payload)})")

    # ------------------------------------------------------------ flight route
    ROUTE_TTL_S = 6 * 3600  # in memory only; routes per callsign rarely change within a day

    def _lookup_route(self, hex_: str):
        a = self.known.get(hex_) or {}
        cs = (a.get("callsign") or "").strip().upper()
        if not is_route_callsign(cs):
            self._send_route(hex_, None, None, a)
            return
        cached = self.route_cache.get(cs)
        if cached and time.monotonic() - cached[0] < self.ROUTE_TTL_S:
            self._send_route(hex_, cached[1], None, a)
            return
        self.js(f"App.setRoute({json.dumps(hex_)}, {{\"loading\": true}})")
        routes = self.routes
        job = Job(lambda: routes.fetch(cs))
        job.signals.done.connect(lambda r: self._on_route(hex_, cs, r, None))
        job.signals.failed.connect(lambda e: self._on_route(hex_, cs, None, e))
        self._start(job)

    def _on_route(self, hex_, cs, route, err):
        if err is None:
            self.route_cache[cs] = (time.monotonic(), route)
        self._send_route(hex_, route, err.message if err else None, self.known.get(hex_) or {})

    def _send_route(self, hex_, route, error, a):
        payload = {"route": route, "error": error, "source": self.routes.name,
                   "plausible": route_plausible(route, a.get("lat"), a.get("lon")) if route else None}
        self.js(f"App.setRoute({json.dumps(hex_)}, {json.dumps(payload)})")

    def search(self, query: str):
        query = query.strip()
        if not query:
            return
        self.statusBar().showMessage(f"Searching “{query}” on {self.source.name}…")
        src, gen = self.source, self.gen
        job = Job(lambda: src.lookup(query))
        job.signals.done.connect(lambda hits: self._on_search_done(gen, query, hits))
        job.signals.failed.connect(lambda e: self.statusBar().showMessage(
            f"Search failed: {e.message}", 8000))
        self._start(job)

    def _on_search_done(self, gen, query, hits):
        if gen != self.gen:
            return
        if not hits:
            self.statusBar().showMessage(f"“{query}”: Not currently tracked", 8000)
            self.js(f"App.toast({json.dumps('Not currently tracked: ' + query)})")
            return
        self.statusBar().showMessage(f"Found {hits[0].get('callsign') or hits[0]['hex']}", 5000)
        self._remember(hits)
        payload = json.dumps({"aircraft": hits, "source": self.source.name, "merge": True})
        self.js(f"App.update({payload}); App.focus({json.dumps(hits[0]['hex'])})")

    # ------------------------------------------------------------ status
    def _update_status(self):
        parts = [f"{self.count:,} aircraft", self.source.name]
        if PROXY.url:
            parts.append("via proxy")
        elif PROXY.error:
            parts.append("proxy not usable — offline")
        if self.last_update is None:
            parts.append("waiting for data…")
        else:
            parts.append(f"updated {time.monotonic() - self.last_update:.0f} s ago")
        q = self.source.quota
        if q and q.known:
            text = f"quota {q.remaining:,}" + (f"/{q.limit:,}" if q.limit else "") + " left"
            if self.quota_paced:
                text += f" — refreshing every {_fmt_s(self.effective_interval)} to make it last"
            parts.append(text)
        if self.error:
            parts.append(f"⚠ {self.error}")
        self.status_label.setText(" · ".join(parts))

    # ------------------------------------------------------------ lifecycle
    def closeEvent(self, ev):
        self.settings.geometry = self.saveGeometry()
        self.settings.sync()
        super().closeEvent(ev)

    def _finish_smoke_test(self):
        def done(raw):
            try:
                stats = json.loads(raw) if raw else None
            except (TypeError, ValueError):
                stats = None
            path = self.args.screenshot
            if path:
                self.webview.grab().save(path)
            errors = self.page.js_errors
            print(json.dumps({"stats": stats, "status": self.status_label.text(),
                              "js_errors": errors}))
            ok = not errors and isinstance(stats, dict) and stats.get("count", 0) > 0
            QApplication.instance().exit(0 if ok else 1)
        if self.js_ready:
            self.page.runJavaScript("JSON.stringify(App.stats())", 0, done)
        else:
            done(None)


def _fmt_s(s: float) -> str:
    return f"{s:.0f} s" if s < 90 else f"{s / 60:.0f} min" if s < 5400 else f"{s / 3600:.1f} h"


def _outage(v: str):
    a, b = v.split(":")
    return float(a), float(b)


def parse_args(argv=None):
    p = argparse.ArgumentParser(prog="squawk", description="Live ADS-B flight tracker")
    p.add_argument("--version", action="version", version=f"Squawk {__version__}")
    p.add_argument("--mock", action="store_true", help="offline mode with simulated traffic")
    p.add_argument("--mock-count", type=int, default=300, metavar="N",
                   help="number of simulated aircraft (default 300)")
    p.add_argument("--mock-outage", type=_outage, metavar="START:END",
                   help="simulate a network outage between these seconds after launch")
    p.add_argument("--smoke-test", type=float, metavar="SECONDS",
                   help="quit after SECONDS; exit code 1 on JS errors or no aircraft")
    p.add_argument("--screenshot", metavar="PATH", help="with --smoke-test: save a screenshot")
    p.add_argument("--proxy", metavar="URL",
                   help="proxy for this run (overrides the setting), e.g. socks5h://127.0.0.1:9050")
    p.add_argument("-v", "--verbose", action="store_true")
    return p.parse_args(argv)


def configure_proxy(url: str | None) -> None:
    """Route API calls and QtWebEngine (map tiles) through the proxy. Must run before the
    QApplication exists, because Chromium reads its flags once at startup."""
    PROXY.set(url)
    if PROXY.url:
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} {chromium_proxy_flag(PROXY.url)}".strip()
        log.info("using proxy %s", PROXY.url)
    elif PROXY.error:
        # Fail closed: tiles go to an unreachable proxy, API calls are refused.
        flags = os.environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        os.environ["QTWEBENGINE_CHROMIUM_FLAGS"] = f"{flags} --proxy-server=socks5://127.0.0.1:1".strip()
        log.error("%s — not connecting", PROXY.error)


def main(argv=None) -> int:
    args = parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO,
                        format="%(levelname)s %(name)s: %(message)s")
    configure_proxy(args.proxy if args.proxy is not None else Settings(keyring=None).proxy)
    if sys.platform == "win32":
        # Windows groups taskbar buttons by AppUserModelID; without one the window shows up
        # as python.exe with the Python icon. (Linux uses setDesktopFileName below.)
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Squawk")
    QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
    register_scheme()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Squawk")
    app.setOrganizationName("Squawk")
    app.setApplicationVersion(__version__)
    app.setDesktopFileName("squawk")
    win = MainWindow(args)
    win.show()
    return app.exec()
