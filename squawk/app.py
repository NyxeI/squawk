# SPDX-License-Identifier: GPL-3.0-only
"""Main window, toolbar, status bar and the poller."""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import sys
import time
import zlib
from pathlib import Path

from PySide6.QtCore import QObject, QPoint, QRunnable, QThreadPool, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QDesktopServices, QIcon, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (QApplication, QComboBox, QDialog, QLabel, QLineEdit, QMainWindow,
                               QMenu, QMessageBox, QSizePolicy, QSpinBox, QToolBar, QWidget)

from squawk import USER_AGENT, __version__
from squawk.backoff import Backoff, quota_interval
from squawk.bridge import Bridge
from squawk.dialog import SettingsDialog, chrome_qss, overlay_style
from squawk.settings import Settings, profile_dir
from squawk.sources import SOURCES, Source, SourceError, make_source
from squawk.sources.base import PROXY, chromium_proxy_flag, coarse_query, distance_nm
from squawk.sources.mock import MockSource
from squawk.sources.photos import PROVIDERS as PHOTO_PROVIDERS, MockPhotos
from squawk.sources.routes import MockRoutes, RouteLookup, is_route_callsign, route_plausible
from squawk.webscheme import HOME, SCHEME, WebSchemeHandler, is_home, register_scheme
from squawk.widget import IconWindow, WidgetWindow

log = logging.getLogger("squawk")
ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web"
ICON = ROOT / "packaging" / "squawk.svg"


def area_query(view: dict, overwatch: dict):
    """The blurred area to fetch: the Overwatch circle while it is on (the view then follows
    one aircraft and would miss others entering the circle), otherwise the view."""
    if overwatch["on"]:
        lat, lon = overwatch["pin"]
        return coarse_query(lat, lon, float(overwatch["radius_nm"]))
    return coarse_query(view["lat"], view["lon"], min(view["radius_nm"], 250.0))


# Overwatch's "Track first" triggers; keep in sync with OW_TRIGGERS in web/app.js.
TRIGGER_TESTS = {"military": lambda a: a.get("military"), "fastjet": lambda a: a.get("category") == "A6",
                 "supersonic": lambda a: (a.get("mach") or 0) >= 1, "emergency": lambda a: a.get("emergency")}


def widget_alerts(aircraft: list, overwatch: dict) -> set:
    """Hexes of fresh aircraft inside the watch circle that match a trigger: they make the passive
    widget pop up. Worked out here, not in the page, so it also works while the page is hidden."""
    if not overwatch["on"]:
        return set()
    (lat, lon), r = overwatch["pin"], overwatch["radius_nm"]
    return {a["hex"] for a in aircraft
            if any(TRIGGER_TESTS[t](a) for t in overwatch["triggers"]) and (a.get("seen_s") or 0) < 30
            and distance_nm(lat, lon, a["lat"], a["lon"]) <= r}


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
            del self.js_errors[:-100]  # only the tests read them; a kiosk runs for weeks
            log.error("JS %s", text)
        else:
            log.debug("JS %s", text)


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
        self.backoff = Backoff(cap_s=60.0)  # the area source
        # World snapshots (OpenSky) back off on their own: a used-up OpenSky quota must not stop
        # the area source once the user zooms back in, nor a world success clear its backoff.
        self.world_backoff = Backoff(cap_s=600.0)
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
        # Desktop widget (squawk/widget.py): made on first use, so their translucency is set
        # before they are first shown. alerts = what makes a passive widget pop up.
        self.in_widget = False
        self.widget_win: WidgetWindow | None = None
        self.icon_win: IconWindow | None = None
        self.alerts: set[str] = set()
        self.hide_timer = QTimer(self, singleShot=True, interval=5000, timeout=self._show_widget_or_icon)

        self._build_ui()
        self._build_web()
        # Transparent radar background (Linux): Qt gives the window an alpha channel only before
        # it is shown (set later, the page stayed opaque on Hyprland), so it applies at start.
        self.see_through = self.settings.radar_background == "transparent"
        if self.see_through:
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.page.setBackgroundColor(Qt.transparent)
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
        # On the toolbar only, so Ctrl+W does nothing on the round screen, which offers no widget
        self.widget_action = tb.addAction("Widget", lambda: self.set_widget_mode(not self.in_widget))
        self.widget_action.setShortcut(QKeySequence("Ctrl+W"))
        self.widget_action.setToolTip(
            "Shrink Squawk to the watch circle in a small window in the screen corner (Ctrl+W)")
        tb.addAction("Settings…", self._open_settings)
        self.passive_action = QAction("Only on alerts", self, checkable=True,
                                      checked=self.settings.widget_passive)
        self.passive_action.setShortcut(QKeySequence("Ctrl+M"))
        self.passive_action.toggled.connect(self._on_passive_toggled)
        self.addAction(self.passive_action)
        self.addAction(self.radar_action)  # keep Ctrl+R / Ctrl+O working while the toolbar is hidden
        self.addAction(self.ow_action)

        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label, 1)
        QShortcut(QKeySequence(Qt.Key_Escape), self, activated=lambda: self.call("deselect"))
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

    def call(self, fn: str, *args):
        """App.fn(…) in the page, each argument passed as JSON."""
        self.js(f"App.{fn}({', '.join(json.dumps(a) for a in args)})")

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
               'display': self._display()}
        self.call("init", cfg)
        self._apply_overwatch()
        if self.in_widget:
            self._widget_clicks(True)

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
        backoff = self.world_backoff if wide else self.backoff
        if backoff.active:
            earliest = max(earliest, backoff.until)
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
        job.signals.failed.connect(lambda e: self._on_fetch_failed(gen, e, wide))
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
        (self.world_backoff if wide else self.backoff).success()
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
        self.alerts = widget_alerts(aircraft, self.settings.overwatch)
        if self.in_widget and self.settings.widget_passive:  # before the page: its lock-on looks up the route
            if self.alerts:
                self.hide_timer.stop()
                self._show_widget_or_icon()
            elif self.widget_win.isVisible() and not self.hide_timer.isActive():
                self.hide_timer.start()  # gone: back to the icon in 5 s
        self._remember(aircraft)
        for h in [h for h, t in self.known_at.items() if self.last_update - t > self.KNOWN_TTL_S]:
            del self.known[h], self.known_at[h]
        self.call("update", {"aircraft": aircraft, "source": self.source.name, "wide": wide})
        self._update_status()

    # Aircraft stay known as long as the page shows them (PRUNE_AFTER_MS in web/app.js), so a click
    # on one the last fetch didn't return (the area moved) still finds its callsign and position.
    KNOWN_TTL_S = 60

    def _remember(self, aircraft: list):
        now = time.monotonic()
        for a in aircraft:
            self.known[a["hex"]] = a
            self.known_at[a["hex"]] = now

    def _on_fetch_failed(self, gen, e: SourceError, wide: bool = False):
        if gen != self.gen:
            return
        self.in_flight = False
        self.pending = False
        if wide:
            wait = self.world_backoff.fail(WORLD_INTERVAL_S, e.retry_after)
        else:
            wait = self.backoff.fail(self.interval, e.retry_after)
        self.error = f"{e.message} — retrying in {_fmt_s(wait)}"
        log.warning(self.error)
        self.call("setError", e.message)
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
        self.call("setError", None)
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
        qss = chrome_qss(radar)
        if self.see_through and not radar:  # map-look chrome has no background of its own
            qss += "QToolBar, QStatusBar { background: palette(window); }"
        self.toolbar.setStyleSheet(qss)
        self.statusBar().setStyleSheet(qss)
        self.call("setStyle", self._display())

    def _display(self) -> dict:
        """settings.display for the page; until a restart makes the window translucent, a
        transparent background shows as the black scope (an opaque window would show white)."""
        d = self.settings.display
        d["widget"] = self.in_widget
        if self.in_widget:  # the widget window is always translucent; it is not a round screen
            d.update(round=False, details="side")
        elif d["background"] == "transparent" and not self.see_through:
            d["background"] = "black"
        return d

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
        m.addAction("Leave round screen mode", self._confirm_leave_round)
        m.popup(self.mapToGlobal(QPoint((self.width() - m.sizeHint().width()) // 2, 70)))

    def _confirm_leave_round(self):
        """On a round display the toolbar's Settings lands outside the circle: no way back by touch."""
        box = QMessageBox(QMessageBox.NoIcon, "Squawk", "Leave round screen mode?", parent=self)
        box.setInformativeText("On a round display most of the toolbar, Settings included, is then "
                               "outside the visible area, with no way back by touch.")
        leave = box.addButton("Leave", QMessageBox.AcceptRole)
        box.setDefaultButton(box.addButton("Stay", QMessageBox.RejectRole))
        overlay_style(box, px=18)
        box.exec()
        if box.clickedButton() is leave:
            self._leave_round()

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
        self.call("setOverwatch", ow)

    def _overwatch_changed(self):
        self.settings.sync()
        self._apply_overwatch()
        self.poll_timer.stop()
        self.request_fetch()  # the fetch area moved

    def _on_overwatch_toggled(self, on: bool):
        if on and self.settings.overwatch_pin is None:
            self.call("toast", "Right-click the map to place the Overwatch pin")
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
            self._apply_settings(dlg)

    def _apply_settings(self, dlg: SettingsDialog):
        s = self.settings
        keys, ow, proxy = (s.opensky_credentials, s.adsblol_key), s.overwatch, s.proxy
        dlg.save(s)
        if self.widget_win:
            self.widget_win.setFixedSize(s.widget_size, s.widget_size)
        self.passive_action.setChecked(s.widget_passive)
        self._apply_display()
        self._apply_overwatch()
        if s.proxy != proxy:
            self.statusBar().showMessage("Proxy change takes effect after a restart", 10000)
        elif s.radar_background == "transparent" and not self.see_through:
            self.statusBar().showMessage("Transparent background takes effect after a restart", 10000)
        s.sync()
        # Only a new key or login starts the source over: anything else keeps its rate limiter,
        # quota pacing and backoff, or a Settings save would send a request at once (even after a 429).
        if (s.opensky_credentials, s.adsblol_key) != keys:
            if s.opensky_credentials != keys[0]:
                self.world_backoff.success()
            self._switch_source(self.source.key)
        elif s.overwatch != ow:  # the fetch area may have moved; spacing and backoff still apply
            self.poll_timer.stop()
            self.request_fetch()

    # ------------------------------------------------------------ desktop widget
    def start(self):
        """Show the app the way it was left: full window or widget."""
        if self.settings.widget_on and self.settings.overwatch_pin is not None:
            self.set_widget_mode(True)
        else:
            self.show()

    def set_widget_mode(self, on: bool):
        """Run as the widget (the watch circle in a small window) or as the full window.
        The same page moves between the two windows, so nothing is fetched twice."""
        if on == self.in_widget:
            return
        if on and self.settings.overwatch_pin is None:
            self.call("toast", "Right-click the map to place the Overwatch pin first")
            return
        self.in_widget = self.settings.widget_on = on
        # With the main window hidden, only Quit and closing the widget (Floating.closed) end the
        # app, not Qt's last-window rule (which may not count the widget's Tool windows).
        QApplication.setQuitOnLastWindowClosed(not on)
        if on:
            self._apply_display()  # first: Overwatch going on must not start a lock-on zoom animation
            if self.widget_win is None:
                self.widget_win, self.icon_win = WidgetWindow(self.settings), IconWindow(self.settings)
                for w in (self.widget_win, self.icon_win):
                    w.addActions([self.widget_action, self.passive_action])  # Ctrl+W / Ctrl+M where the focus is
                    w.menuRequested.connect(lambda pos, w=w: self._widget_menu(w, pos))
                    w.closed.connect(self._quit)
            self.ow_action.setChecked(True)  # the widget shows the watch circle
            self.widget_win.layout().addWidget(self.takeCentralWidget())
            self.page.setBackgroundColor(Qt.transparent)  # the transparent radar shows the desktop
            self.hide()
            self._show_widget_or_icon()
        else:
            self._widget_clicks(False)
            self.hide_timer.stop()
            self.widget_win.hide()
            self.icon_win.hide()
            self.setCentralWidget(self.webview)
            self.page.setBackgroundColor(Qt.transparent if self.see_through else Qt.white)
            self.show()
        self.settings.sync()
        self._apply_display()

    def _show_widget_or_icon(self):
        """The widget, or in passive mode the headset icon until an alert is in the circle."""
        if not self.in_widget:
            return
        show, hide = self.widget_win, self.icon_win
        if self.settings.widget_passive and not self.alerts:
            show, hide = hide, show
        show.show_placed()
        hide.hide()
        self._widget_clicks(True)

    def _widget_clicks(self, on: bool):
        """In the widget, clicks move the window or open its menu instead of reaching the page.
        The view's input widget exists only once it was shown, and a new page process may bring
        a new one: so this runs on every show and page load (installing twice is harmless)."""
        if proxy := self.webview.focusProxy():
            (proxy.installEventFilter if on else proxy.removeEventFilter)(self.widget_win)

    def _on_passive_toggled(self, on: bool):
        self.settings.widget_passive = on
        self.settings.sync()
        self.hide_timer.stop()
        self._show_widget_or_icon()

    def _widget_menu(self, win, pos):
        m = QMenu(win)  # a Wayland pop-up needs its own window as parent
        m.setAttribute(Qt.WA_DeleteOnClose)
        overlay_style(m)
        m.addAction(self.passive_action)
        m.addAction("Open full window", lambda: self.set_widget_mode(False)).setShortcut(
            self.widget_action.shortcut())  # only shown: the key itself is widget_action's
        m.addSeparator()
        m.addAction("Quit", self._quit)
        m.popup(pos)

    def _quit(self):
        self.settings.sync()
        QApplication.quit()

    # ------------------------------------------------------------ flight history
    HISTORY_TTL_S = 300

    def _on_selected(self, hex_: str, auto: bool = False):
        self.selected = hex_
        if not hex_ or (self.in_widget and not self.widget_win.isVisible()):
            return  # a hidden passive widget shows none of it: no route, photo or history requests
        self._lookup_route(hex_)
        self._lookup_photo(hex_)
        cached = self.history.get(hex_)
        if cached and time.monotonic() - cached[0] < self.HISTORY_TTL_S:
            self._send_history(hex_, cached[1], None)
            return
        if auto and not self.settings.overwatch_history:  # saves 2 adsb.lol requests per lock-on
            self.call("setHistory", hex_, {"off": True})
            return
        self.call("setHistory", hex_, {"loading": True})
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
        self.call("setHistory", hex_, {"points": points or [], "error": error})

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
            self.call("setPhoto", hex_, {"off": True})
            return
        ck = (prov.key, hex_)
        cached = self.photo_cache.get(ck)
        if cached and time.monotonic() - cached[0] < self.PHOTO_TTL_S:
            self._send_photo(hex_, cached[1], None, prov)
            return
        self.call("setPhoto", hex_, {"loading": True})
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
        self.call("setPhoto", hex_, {"photo": photo, "error": error, "source": prov.name})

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
        self.call("setRoute", hex_, {"loading": True})
        routes = self.routes
        job = Job(lambda: routes.fetch(cs))
        job.signals.done.connect(lambda r: self._on_route(hex_, cs, r, None))
        job.signals.failed.connect(lambda e: self._on_route(hex_, cs, None, e))
        self._start(job)

    def _on_route(self, hex_, cs, route, err):
        if err is None:
            now = time.monotonic()  # drop expired routes, or Overwatch on a kiosk keeps every one
            self.route_cache = {c: v for c, v in self.route_cache.items() if now - v[0] < self.ROUTE_TTL_S}
            self.route_cache[cs] = (now, route)
        self._send_route(hex_, route, err.message if err else None, self.known.get(hex_) or {})

    def _send_route(self, hex_, route, error, a):
        payload = {"route": route, "error": error, "source": self.routes.name,
                   "plausible": route_plausible(route, a.get("lat"), a.get("lon")) if route else None}
        self.call("setRoute", hex_, payload)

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
            self.call("toast", "Not currently tracked: " + query)
            return
        self.statusBar().showMessage(f"Found {hits[0].get('callsign') or hits[0]['hex']}", 5000)
        self._remember(hits)
        self.call("update", {"aircraft": hits, "source": self.source.name, "merge": True})
        self.call("focus", hits[0]["hex"])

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
    win.start()
    return app.exec()
