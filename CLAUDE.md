# Squawk — notes for Claude Code

Squawk is a Linux desktop flight tracker: PySide6 (Qt 6) + QtWebEngine + Leaflet 1.9.4 (stored
locally in `web/leaflet/`), using free ADS-B sources. The original brief is `SPEC.md`; it was
written when the project was still called *SkyTrack*. **Current state, findings and open
items: `STATUS.md`. Read it first and update it at the end of a session.**

## Commands

```sh
python -m squawk                 # live (default source adsb.fi)
python -m squawk --mock          # offline simulated traffic (--mock-count N, --mock-outage A:B)
python -m pytest -q              # 26 tests incl. offscreen smoke test (~7 s)

# end-to-end UI checks, offscreen, with throwaway settings (modes: interaction | outage | perf | live SRC)
S=$(mktemp -d); QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" \
  XDG_CONFIG_HOME=$S/cfg XDG_DATA_HOME=$S/data PYTHONPATH=. python tools/ui_checks.py interaction $S

# test install.sh without touching the real ~/.local
H=$(mktemp -d); env -u XDG_DATA_HOME HOME=$H ./install.sh
```

Dependencies on this machine come from Arch packages: `pyside6`, `qt6-webengine`,
`python-requests`, `python-pytest` (Python 3.14, PySide6 6.12).

## Layout

- `squawk/app.py`: main window, toolbar, status bar, poller (single-shot QTimer; in-flight guard,
  per-source spacing, `Backoff`, quota pacing), search, history fetch, `--smoke-test`.
- `squawk/bridge.py`: QWebChannel object (JS → Python). Python → JS goes through `runJavaScript("App.…")`.
- `squawk/sources/`: `base.py` (Source interface, `http_request`, `Quota`, `RateLimiter`),
  `adsbx_v2.py` (adsb.fi / adsb.lol / airplanes.live share one parser; adsb.lol trace client),
  `opensky.py` (OAuth2 token manager, `/tracks`), `mock.py` (fixtures + synthetic orbits),
  `routes.py` (callsign → origin/destination via adsbdb, plausibility check, `MockRoutes`).
- `squawk/backoff.py`: `Backoff` and `quota_interval` (pure Python, unit-tested).
- `squawk/settings.py`: QSettings INI at `~/.config/Squawk/Squawk.ini`, created 0600; migrates once
  from `~/.config/SkyTrack/SkyTrack.ini`.
- `web/app.js`: JS aircraft store (keyed by hex), markers updated in place, trail + history,
  details panel. `App._debug()` exists for `tools/ui_checks.py`.
- `tests/fixtures/`: real API responses recorded 2026-12-02, plus hand-written edge cases.
  `adsbdb_route_*.json` are **hand-written with invented callsigns**: adsbdb's route data may
  not be republished, so never commit recorded adsbdb responses (or a route cache on disk).

## Pitfalls already hit (don't rediscover them)

- QtWebEngine in this Qt version has `LocalContentCanAccessFileUrls` **off** for a named profile.
  Without enabling it, `index.html` loads but none of its scripts do, and the map stays blank.
- PySide6 6.12: `QUrl.adjusted(QUrl.RemoveFragment | QUrl.RemoveQuery)` raises a TypeError, which
  broke `acceptNavigationRequest`. Compare `url.toLocalFile()` instead.
- `runJavaScript` callbacks get an empty value for JS objects: return `JSON.stringify(...)`.
- SVG `<use>` icons need `fill: currentColor` on the `<svg>`, or the altitude color isn't applied.
- QSettings writes the file by itself; file permissions are therefore set when it is created.
- The page holds the QWebChannel bridge: only the local `index.html` may load in the main frame
  (`Page.acceptNavigationRequest`). Links open in the system browser. Keep it that way.
- Mock data must keep `seen_s = 0`, or fixture aircraft show as stale.

## API etiquette (shared IP quota!)

- **adsb.lol: 500 requests/day per IP without a key.** Every `/v2/*` and `/1/trace/*` call counts,
  including manual `curl` probes and the user's own running app. Use `--mock` for development and
  keep live probes to a handful.
- adsbdb.com (routes): no documented limit; Squawk sends at most 1 request/s, only on select,
  cached 6 h per callsign. adsb.lol `/api/0/routeset` returned empty 201s on 2026-12-03.
- adsb.fi: 1 request/s. OpenSky anonymous: 400 credits/day. airplanes.live: currently 403.
- Every request must send the `USER_AGENT` from `squawk/__init__.py`.

## Conventions

- License GPL-3.0-only, copyright **Nyxel**; every source file starts with
  `# SPDX-License-Identifier: GPL-3.0-only` (`//` in JS).
- Git identity is repo-local `Nyxel <>` (empty email). Never commit with the global identity.
  End commit messages with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Commit only when the user asks. Remote: public repo https://github.com/NyxeI/squawk
  (`origin`, created 2026-12-03); never push without being asked.
- User-facing text in English. The user writes in English or German.
- Before calling a change done: `pytest`, and for UI changes `tools/ui_checks.py interaction`.
