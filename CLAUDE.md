# Squawk — notes for Claude Code

Squawk is a desktop flight tracker for Linux and Windows: PySide6 (Qt 6) + QtWebEngine + Leaflet 1.9.4 (stored
locally in `web/leaflet/`), using free ADS-B sources. The original brief is `SPEC.md`; it was
written when the project was still called *SkyTrack*. **Current state, findings and open
items: `STATUS.md`. Read it first and update it at the end of a session.**

## Commands

```sh
python -m squawk                 # live (default source adsb.fi)
python -m squawk --mock          # offline simulated traffic (--mock-count N, --mock-outage A:B)
python -m pytest -q              # 113 tests incl. offscreen smoke test (~8 s)

# end-to-end UI checks, offscreen, with throwaway settings
# (modes: interaction | radar | round | widget | outage | perf | perf-radar | security | live SRC |
# readme = regenerate docs/screenshots, pass that dir instead of $S; perf-radar
# reads RADAR_BG=dark|black). Isolate the cache too, or tiles
# come from (and go into) the real ~/.cache/Squawk. SQUAWK_PROFILE_DIR isolates settings,
# web profile and tile cache on Linux and Windows; XDG_* catch the rest on Linux.
S=$(mktemp -d); QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" \
  SQUAWK_PROFILE_DIR=$S/profile \
  XDG_CONFIG_HOME=$S/cfg XDG_DATA_HOME=$S/data XDG_CACHE_HOME=$S/cache \
  PYTHONPATH=. python tools/ui_checks.py interaction $S

# test install.sh without touching the real ~/.local
H=$(mktemp -d); env -u XDG_DATA_HOME HOME=$H ./install.sh
```

Dependencies on this machine come from Arch packages: `pyside6`, `qt6-webengine`,
`python-requests`, `python-pytest` (Python 3.14, PySide6 6.12). Optional and not installed yet:
`python-pysocks` (SOCKS proxy), `python-keyring` (secrets in KWallet's Secret Service).

## Platforms (Linux and Windows)

- One codebase. Each platform difference is a single `if sys.platform == "win32":` branch with
  a comment; the Linux path stays as it was. Current branches: `Settings._protect` (no chmod on
  Windows; `%APPDATA%` ACLs instead), `main()` (taskbar AppUserModelID), keyring hint text in
  the settings dialog, `Settings.RADAR_BACKGROUNDS` (no `transparent` on Windows). The user-facing list of differences is the table in README
  ("Platform differences"): keep it in sync.
- Installers: `install.sh` (Linux) and `install.ps1` (Windows) follow the same steps; change
  both together. `install.ps1` can't be run here (no PowerShell); CI runs it on
  `windows-latest` (`.github/workflows/tests.yml`, offline/mock only).
- Windows ignores `XDG_*` (Qt takes AppData from the known folders, not env vars, and also
  not from `APPDATA`). Isolate with `SQUAWK_PROFILE_DIR` (`settings.profile_dir()`).
- The `squawk://` handler refuses `\` and `:` on every platform (drive letters, UNC, NTFS
  streams); keep the rules identical on both.
- `.gitattributes` keeps `web/leaflet/` and `tests/fixtures/` byte-exact (`leaflet.css` ships
  with CRLF and is SHA-256 checked). `packaging/squawk.ico` is generated from `squawk.svg`:
  `magick packaging/squawk.svg -background none -define icon:auto-resize=256,64,48,32,24,16 packaging/squawk.ico`.

## Layout

- `squawk/app.py`: main window, toolbar, status bar, poller (single-shot QTimer; in-flight guard,
  per-source spacing, `Backoff`, quota pacing), search, history fetch, `--smoke-test`.
  Zoomed out past 250 nm with Overwatch off ("wide"), the poller fetches an OpenSky world
  snapshot (`fetch_world`, cached `WORLD_INTERVAL_S`), and `thin_world()` sends the page one
  aircraft per screen cell; a `wide` update replaces the page's whole set.
  Python → JS: `self.call("fn", *args)` = `App.fn(…)` with every argument as JSON.
- `squawk/dialog.py`: the Settings window (`SettingsDialog`, tabs; `save()` writes every field) and
  the Qt styling shared with the round-screen menu and the toolbar (`TOKENS`, `overlay_style()`,
  `_qss()`, `chrome_qss()`, `mono_family()`).
- `squawk/bridge.py`: QWebChannel object (JS → Python). Python → JS goes through `runJavaScript("App.…")`.
- `squawk/sources/`: `base.py` (Source interface, `http_request`, `Quota`, `RateLimiter`),
  `adsbx_v2.py` (adsb.fi / adsb.lol / airplanes.live share one parser; adsb.lol trace client),
  `opensky.py` (OAuth2 token manager, `/tracks`), `mock.py` (fixtures + synthetic orbits),
  `routes.py` (callsign → origin/destination via adsbdb, plausibility check, `MockRoutes`),
  `photos.py` (airport-data.com / Planespotters thumbnail by hex, downloaded in Python and sent
  to the page as a `data:` URL, so the CSP has no photo host; `MockPhotos` for `--mock`).
- `squawk/backoff.py`: `Backoff` and `quota_interval` (pure Python, unit-tested).
- `squawk/settings.py`: QSettings INI at `~/.config/Squawk/Squawk.ini`, created 0600; migrates once
  from `~/.config/SkyTrack/SkyTrack.ini`.
- `web/app.js`: JS aircraft store (keyed by hex), markers updated in place, trail + history,
  details panel. `App._debug()` exists for `tools/ui_checks.py`. Radar look: `App.setStyle()`,
  `body.radar`, `shapeFor()` returns `"radar"` (target + leader + data block divIcon), and the
  `Scope` canvas (history dots, range rings, coastlines from `web/data/coast.js`, built by
  `tools/make_coast.py` from Natural Earth). Range rings centre on the nearest area control
  centre from `web/data/acc.js` (hand-made, town-level positions; 4th field = ICAO prefix,
  which also picks the squawk table). Display settings live
  under `display/*`. `display/details` = `bar`/`float` turns the details panel into a bottom
  bar (`body.bar`, `body.bar-float`; a CSS grid laid out like a flight strip; the round screen
  ignores it). `#p-fields` has one `<tbody>` per section, so the bar can set them side by side.
- Desktop widget: `squawk/widget.py` (`WidgetWindow`, square; `IconWindow`, round mask: both
  frameless, on top, Tool, translucent; titles *Squawk widget* / *Squawk icon* for compositor rules).
  `MainWindow.set_widget_mode()` moves the one `QWebEngineView` between the main window and the
  widget (one page, one poller); `_display()["widget"]` → `body.widget`, `setWidget()` /
  `fitCircle()` in `web/app.js` (fractional zoom, map interaction off, never follows). Ctrl+W toggles it.
  Passive (`widget/passive`, Ctrl+M): `widget_alerts()` in `app.py` (mirrors `OW_TRIGGERS`) decides
  icon vs widget per poll; `hide_timer` = 5 s. Wayland: position/on-top only via compositor rules.
- Overwatch: `overwatchStep()` / `setOverwatch()` in `web/app.js` (target choice, lock-on,
  standby), pin via right-click → `Bridge.placeOverwatch` → `overwatch/*` settings →
  `App.setOverwatch`. While on, `area_query()` in `app.py` fetches the blurred pin circle,
  and view changes don't trigger fetches (recentring would burn the quota). Inner circles
  (`overwatch/circles`, JSON, ≤ 4) and triggers (`overwatch/triggers`) are evaluated in the
  page (`owTier()`: priority circle > trigger > closest), triggers also in `widget_alerts()` for
  the widget's pop-up; they never change the fetch area.
- Squawk tooltips: `squawkInfo()` in `web/app.js` reads `web/data/squawk.js`, generated by
  `tools/make_squawk.py` from the EUROCONTROL CAL (.xls → CSV via `soffice`) and the NATS UK
  SSR dataset (.xlsx); US (FAA NBCAP) and German TMZ codes are typed into the script. **Never
  commit the source spreadsheets**: NATS forbids redistributing them as published; only the
  condensed, reworded table goes in the repo. Rebuild when CAL/NATS publish a new edition.
- `tests/fixtures/`: real API responses recorded 2026-12-02, plus hand-written edge cases.
  `adsbdb_route_*.json` are **hand-written with invented callsigns**: adsbdb's route data may
  not be republished, so never commit recorded adsbdb responses (or a route cache on disk).

## Pitfalls already hit (don't rediscover them)

- The page is served from `squawk://app/` (`squawk/webscheme.py`), **not** `file://`, so
  `LocalContentCanAccessFileUrls` can stay off. `register_scheme()` must run before
  `QApplication` (also in `tools/ui_checks.py`). Only files below `web/` with a whitelisted
  suffix are served; `qwebchannel.js` comes from Qt's resource `:/qtwebchannel/qwebchannel.js`.
- `web/index.html` has a strict CSP (no inline script, no eval, `connect-src 'none'`, fonts
  only from self (bundled JetBrains Mono in `web/fonts/`), images only from
  self/data:/tile.openstreetmap.org). New tile servers or inline scripts need a CSP
  change, and CSP violations show up as JS errors in the checks.
- Area queries go through `coarse_query(lat, lon, radius)`; never send the exact view. Its bbox
  (for OpenSky) is derived from the blurred circle only: snapping the view bbox separately once
  leaked a finer position. The page no longer sends a view bbox at all.
- The proxy is applied before `QApplication` (`configure_proxy`), via
  `QTWEBENGINE_CHROMIUM_FLAGS`; changes need a restart. A set-but-unusable proxy must keep the
  app offline (fail closed), never fall back to direct.
- The tile cache lives in `XDG_CACHE_HOME`; tests that don't isolate it see cached tiles even
  when the network is blocked (looked like a proxy leak once).
- PySide6 6.12: `QUrl.adjusted(QUrl.RemoveFragment | QUrl.RemoveQuery)` raises a TypeError, which
  broke `acceptNavigationRequest`. Compare `url.toLocalFile()` instead.
- Transparent radar background: `WA_TranslucentBackground` works only if set before the window
  is first shown; set later (also with `hide()`/`show()` or a new native window) the page stayed
  opaque on Hyprland (2026-12-16). So it applies at start (`MainWindow.see_through`); until a
  restart `_display()` sends `black` instead.
- `runJavaScript` callbacks get an empty value for JS objects: return `JSON.stringify(...)`.
- PySide6 6.12: an event filter on the whole `QApplication` segfaulted (shiboken wrapping a
  QtQuick hover target). The widget filters `webview.focusProxy()` instead, re-installed on every
  show and page load (the proxy exists only once the view was shown).
- Widget mode: send the `widget` display flag before switching Overwatch on, or the lock-on's
  zoom animation swallows `fitCircle()`'s `setView` (the Leaflet pitfall above). Hyprland floats
  the fixed-size frameless window by itself; each Qt `show()` maps a new toplevel, so static
  rules (`move`) apply on every pop-up.
- SVG `<use>` icons need `fill: currentColor` on the `<svg>`, or the altitude color isn't applied.
- QSettings writes the file by itself; file permissions are therefore set when it is created.
- The page holds the QWebChannel bridge: only `squawk://app/index.html` may load in the main frame
  (`Page.acceptNavigationRequest`). Links open in the system browser. Keep it that way.
- Mock data must keep `seen_s = 0`, or fixture aircraft show as stale.
- `will-change: transform` on 2,000 radar markers doubled pan frame times in software
  rendering (each leader line became a compositor layer); radar targets set it to `auto`.
  The `Scope` canvas redraws on `moveend`, not on every `move` frame.
- Leaflet drops a `setView()` that arrives during a zoom animation (~250 ms). In `ui_checks`,
  leave ~0.5 s between a zoom change and the next step that moves the map.
- Settings form alignment (Qt 6.12): a QSS border makes spin boxes and combos 32 px tall
  (`max-height` in QSS is the content box: 18 px gives 24); in a row taller than the label
  (control + note), QFormLayout makes the label 7/4 of its height and centres the text, so cap
  labels at one control height and make checkboxes that tall; read styled sizes
  (`sizeHint()`) only after `overlay_style()`.
- Combo box pop-ups: desktop styles (Kvantum on the user's Hyprland, also Breeze) draw them
  menu-like in their own colours, translucent and blurred, ignoring `QComboBox
  QAbstractItemView` colours. `_qss()` forces a plain list (`combobox-popup: 0`) and paints
  `QComboBoxPrivateContainer` and `::item:selected` itself. Check under Kvantum offscreen with
  `QT_STYLE_OVERRIDE=kvantum` (no translucency offscreen, but the colours show).
- Qt `setFont()` doesn't reach pop-ups (submenus, combo box lists); set fonts as QSS
  (`overlay_style()`).
- Qt widgets: once a widget has a stylesheet, palettes set on its parents are ignored. The
  Settings window, ☰ menu and radar toolbar are coloured with QSS (`_qss()` in `dialog.py`);
  `TOKENS` there mirrors the colours in `web/style.css`.
- `QTabWidget.setTabBar()`: Qt turns `drawBase` off only for the bar it makes itself; a custom
  bar needs `setDrawBase(False)`, or a line runs along the top of the tabs.
- Animations in `ui_checks`: wait with `settle()` (stops the step timer; a bare `QTest.qWait`
  runs later steps inside the current one). Offscreen `grab()` of the web view can return an
  old frame: to look at a mid-animation frame, pause it (`a.pause(); a.currentTime = t`).
- `fetch`/XHR are blocked by the CSP (`connect-src 'none'`): bundled data is shipped as a
  `.js` file and loaded with a `<script>` element (see `Scope.loadCoast`).

## API etiquette (shared IP quota!)

- **adsb.lol: 500 requests/day per IP without a key.** Every `/v2/*` and `/1/trace/*` call counts,
  including manual `curl` probes and the user's own running app. Use `--mock` for development and
  keep live probes to a handful.
- adsbdb.com (routes): no documented limit; Squawk sends at most 1 request/s, only on select,
  cached 6 h per callsign. adsb.lol `/api/0/routeset` returned empty 201s on 2026-12-03.
- adsb.fi: 1 request/s. OpenSky anonymous: 400 credits/day. airplanes.live: currently 403.
- Every request must send the `USER_AGENT` from `squawk/__init__.py` (`Squawk/<version>`, no URL
  on purpose, so requests can't be tied to the GitHub account). **Only exception:** Planespotters
  answers 403 without a contact in the UA, so `photos.Planespotters` sends
  `Squawk/<version> (+REPO_URL)` (user decision 2026-12-03). Photos are off by default.
- Photos: a result without photographer and https link back is dropped; never commit recorded
  provider responses (photographer credits are third-party data), tests use invented ones.

## Conventions

- License GPL-3.0-only, copyright **Nyxel**; every source file starts with
  `# SPDX-License-Identifier: GPL-3.0-only` (`//` in JS).
- Git identity is repo-local `Nyxel <>` (empty email). Never commit with the global identity.
  Commit with `TZ=UTC git commit …` so commits don't reveal the user's timezone (decided
  2026-12-03; older commits keep +0100, no history rewrite).
  End commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Commit only when the user asks. Remote: public repo https://github.com/NyxeI/squawk
  (`origin`, created 2026-12-03); never push without being asked.
- User-facing text in English. The user writes in English or German.
- Before calling a change done: `pytest`, and for UI changes `tools/ui_checks.py interaction`.
