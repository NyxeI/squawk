# SkyTrack — Linux Flight Tracker (Design Spec)

> **Note (2026-12-02):** the project was renamed from *SkyTrack* to **Squawk**. This brief is
> kept as originally written; paths like `skytrack/` are now `squawk/`. See `STATUS.md` for
> where the implementation differs from this spec.

> Hand this file to Claude Code as the project brief. Build in the milestone order in §11.
> Do not add paid APIs or API keys as hard requirements.

## 1. Goal and scope

A native Linux desktop app that shows live aircraft on a map, similar to Flightradar24.
It uses only free, community ADS-B data sources.

**MVP (must have)**
- Live map with aircraft icons rotated to their heading and colored by altitude
- Auto-refresh of aircraft in the visible map area
- Click an aircraft to open a details panel: callsign, registration, type, altitude, speed, vertical rate, heading, squawk, position, last seen
- A trail of the selected aircraft's path, built from the positions seen during the session
- Search by callsign, registration or ICAO hex
- Data-source selector and refresh-interval setting
- Emergency squawks (7500/7600/7700) highlighted
- Settings and last map view remembered between launches

**Phase 2 (nice to have)**
- Likely route (origin to destination), looked up by callsign
- Aircraft photo in the details panel, with photographer credit
- "Follow selected aircraft" mode
- Filters: hide ground traffic, altitude range, military-only view (global `/v2/mil`)
- Smooth movement between polls (dead reckoning from ground speed and track)
- Metric/imperial unit toggle
- Light and dark map themes

**Out of scope:** flight schedules, delays, gates, historical playback, 3D view, accounts, mobile.

## 2. Data sources

All ADSBx-v2-compatible sources share one parser. Responses carry aircraft under `ac` (some older ones use `aircraft`), so accept both.

| Source | Base URL | Area query | Auth | Limits / terms |
|---|---|---|---|---|
| adsb.lol (default) | `https://api.adsb.lol` | `/v2/lat/{lat}/lon/{lon}/dist/{nm}` (max 250 nm) | none (may require a feeder key in future) | free; be polite |
| airplanes.live | `https://api.airplanes.live/v2` | `/point/{lat}/{lon}/{nm}` (max 250 nm) | none | **1 req/s**, non-commercial, no SLA |
| adsb.fi | `https://opendata.adsb.fi/api` | `/v2/lat/{lat}/lon/{lon}/dist/{nm}` | none | public, polite use |
| OpenSky (optional) | `https://opensky-network.org/api` | `/states/all?lamin&lomin&lamax&lomax&extended=1` | anonymous, or OAuth2 client credentials | anon: 400 credits/day, 10 s resolution; registered: 4,000/day |

Lookup endpoints (ADSBx-style sources): `/v2/hex/{hex}`, `/v2/callsign/{cs}`, `/v2/reg/{reg}` (adsb.fi: `/v2/registration/{reg}`), `/v2/mil`, `/v2/sqk/{squawk}`.

OpenSky OAuth2: POST `grant_type=client_credentials`, `client_id` and `client_secret` to
`https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token`.
Send the result as `Authorization: Bearer <token>` and refresh it before it expires (~30 min). Username/password auth no longer works.
OpenSky returns state vectors as positional arrays in metres and m/s. Convert them to the normalized model.

Phase 2 enrichment (**verify these endpoints live before building on them**):
- Routes: adsb.lol `POST /api/0/routeset` with `{"planes":[{"callsign","lat","lng"}]}`. Show the route as "likely" and treat the `plausible` flag as a hint, because routes are guessed from the callsign.
- Photos: Planespotters `GET https://api.planespotters.net/pub/photos/hex/{hex}`. Send a descriptive User-Agent, and always show the photographer and a link back.

Every request sets a `User-Agent: SkyTrack/<version> (+repo URL)` header and a 10 s timeout.

## 3. Tech stack

- **Python 3.10+**, **PySide6** (Qt 6) for the window, toolbar, dialogs and threading
- **QtWebEngine + Leaflet 1.9** for the map. Vendor Leaflet into `web/leaflet/` so it doesn't depend on a CDN.
- **QWebChannel** links Python and JS
- `requests` for HTTP (all HTTP happens in Python, so there are no CORS issues)
- Tiles: OpenStreetMap (light) and CARTO dark, with attribution shown

Alternatives considered: GTK4 + libshumate (more native, but harder icon rotation and fewer examples), and Tauri/Electron (heavier, needs a JS toolchain). PySide6 + Leaflet was chosen for speed of development and map quality.

## 4. Architecture

```
┌──────────── Qt main window (Python) ─────────────┐
│ Toolbar: source ▾ | interval | search | filters  │
│ ┌──────────── QWebEngineView ──────────────────┐ │
│ │  Leaflet map + details panel (HTML/JS)       │ │
│ │       ▲ JS→Py: viewChanged, select, search   │ │
│ │       ▼ Py→JS: App.update(), App.details()   │ │
│ └──────────────────────────────────────────────┘ │
│ Status bar: N aircraft · source · updated 3s ago │
└──────────────────────────────────────────────────┘
        │ QThreadPool workers (never block UI)
        ▼
  sources/*.py → normalize → Aircraft dicts
```

- **Poller** (QTimer): every `interval` seconds, fetch the current view if no fetch is already in flight. Skip ticks rather than queue them.
- **View → query:** JS sends the center, a radius in nm (half the viewport diagonal, capped at 250) and the bbox. When the view moves, a debounced (500 ms) refetch runs.
- If the view is wider than 250 nm, query the center circle and show a notice: "Zoomed out — showing 250 nm around center".
- Workers emit Qt signals that are delivered to the main thread, which calls `runJavaScript("App.update(<json>)")`.
- **Aircraft store:** lives in JS, keyed by hex. Aircraft not seen for 60 s are removed. The trail keeps the last 500 points per aircraft.
- **Errors:** HTTP 429 or a timeout leads to exponential backoff (×2, capped at 60 s) and a status-bar message. The last good data stays on the map, greyed out after 30 s stale.

## 5. Normalized data model

```python
Aircraft = {
  "hex": str,            # ICAO 24-bit, lowercase
  "callsign": str|None,  # stripped
  "reg": str|None, "type": str|None, "desc": str|None, "operator": str|None,
  "lat": float, "lon": float,
  "alt_ft": int|None, "on_ground": bool,
  "gs_kt": float|None, "track_deg": float|None, "vrate_fpm": int|None,
  "squawk": str|None, "emergency": bool,  # 7500/7600/7700 or emergency field
  "military": bool,      # ADSBx dbFlags & 1
  "category": str|None,  # A1..A7 etc. → icon shape
  "seen_s": float, "source": str,
}
```
ADSBx `alt_baro == "ground"` maps to `on_ground=True`. Drop entries without lat/lon.

## 6. UI behavior

- **Icons:** SVG plane silhouette (separate shapes for heavy, light, helicopter and ground vehicle where the category allows), rotated by track. Color follows a continuous altitude scale: ground grey → low orange → mid green → high blue/purple. Emergencies show red with a pulse; the selected aircraft gets an outline.
- **Hover:** tooltip with the callsign.
- **Details panel** (right side, collapsible): header with the callsign and registration, a photo slot (Phase 2), the fields from §1 with dual units (e.g. `35,000 ft · 10,668 m`), the route (Phase 2), and a "Follow" toggle.
- **Deselect:** click empty map or press Esc.
- **Search:** Enter runs a lookup on the active source. Pan to and select the hit; on no result, show "Not currently tracked".
- **Status bar:** aircraft count, source, time since last update, and any error/backoff message.
- Data must handle 2,000+ markers without lag. Update markers in place; never recreate them all.

## 7. Settings (QSettings, `~/.config/SkyTrack/`)

Settings: source, interval (default 5 s; minimum 2 s for ADSBx sources and 30 s for anonymous OpenSky, with a warning about the daily quota), filters, units, theme, last map center/zoom, and OpenSky client ID/secret (stored in plain text, with a warning shown in the dialog).

## 8. Project layout

```
skytrack/
  skytrack/__main__.py      # entry: python -m skytrack
  skytrack/app.py           # QMainWindow, toolbar, status bar, poller
  skytrack/bridge.py        # QWebChannel QObject (slots/signals)
  skytrack/sources/base.py  # Source interface: fetch_area(), lookup(), name, min_interval
  skytrack/sources/adsbx_v2.py  # adsb.lol / airplanes.live / adsb.fi (configured by URL templates)
  skytrack/sources/opensky.py   # + OAuth2 token manager
  skytrack/sources/mock.py      # replays fixtures; used with --mock
  skytrack/enrich.py        # routes + photos with in-memory TTL cache (Phase 2)
  skytrack/settings.py
  web/index.html, web/app.js, web/style.css, web/leaflet/
  tests/fixtures/*.json, tests/test_sources.py
  packaging/skytrack.desktop, packaging/skytrack.svg
  install.sh, requirements.txt, README.md
```

## 9. Packaging and install

- `install.sh`: creates a venv in `~/.local/share/skytrack`, installs the requirements, and writes a launcher to `~/.local/bin/skytrack` and a `.desktop` entry plus icon to `~/.local/share/applications`.
- Runs on X11 and Wayland. Document the fix for blank WebEngine views on some GPUs: `QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu"`.
- Later: Flatpak or AppImage.

## 10. Testing

- Unit tests: each source's parser against saved JSON fixtures (ADSBx `ac`, legacy `aircraft`, OpenSky arrays, `"ground"` altitude, missing fields).
- `--mock` mode replays fixtures with moving positions, so the UI can be developed offline and in CI.
- Smoke test: launch with `QT_QPA_PLATFORM=offscreen --mock`, wait 5 s, grab a screenshot, and assert there are no JS console errors.
- Manual: against each live source, check that the counts look plausible and that pan/zoom triggers refetches.

## 11. Build order for Claude Code

1. Skeleton: window, WebEngine view, Leaflet map, QWebChannel round-trip
2. Mock source + rendering of icons, colors and rotation
3. adsb.lol source, poller, view-based queries, status bar
4. Details panel, selection, trails
5. Search, the other two ADSBx sources, source switcher, settings persistence
6. OpenSky (anonymous + OAuth2)
7. Error handling, backoff and stale-data greying
8. install.sh, .desktop entry, README
9. Phase 2 features

## 12. Acceptance criteria

- Fresh install via `install.sh` launches from the app menu with no API keys
- Over a busy area (e.g. Frankfurt, 100 nm) aircraft appear within 10 s and refresh at the set interval
- UI stays responsive with 2,000 aircraft (no frame stalls > 200 ms when panning)
- Pulling the network cable shows an error and keeps the last data; reconnecting recovers without a restart
- Never exceeds a source's documented rate limit
- `pytest` passes; `--mock` runs fully offline (except map tiles)
