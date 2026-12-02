# SkyTrack

A native Linux desktop app that shows live aircraft on a map. It uses only free, community
ADS-B data and needs no API keys.

- Live map. Aircraft icons are rotated to their track and colored by altitude
  (ground grey → orange → green → blue → purple).
- Automatic refresh of the aircraft in the visible area.
- Details panel with callsign, registration, type, altitude, speed, vertical rate, track,
  squawk, position and last seen. Values are shown in dual units.
- A trail of the selected aircraft's path during the session.
- Search by callsign, registration or ICAO hex (`Ctrl+F`, then Enter).
- Emergency squawks (7500/7600/7700) are shown in red with a pulse.
- Source selector, refresh interval, and the last map view are remembered between launches.

## Install

Requirements: Python 3.10+, and an X11 or Wayland desktop.

```sh
./install.sh            # installs to ~/.local, adds a menu entry
./install.sh --uninstall
```

`install.sh` creates a virtualenv in `~/.local/share/skytrack`. If your system already
provides PySide6 with QtWebEngine (on Arch: `pacman -S pyside6 qt6-webengine`), the venv
reuses it. Otherwise PySide6 is installed from PyPI. The launcher goes to
`~/.local/bin/skytrack`.

### Running from the source tree

```sh
python -m skytrack           # live data (default source: adsb.lol)
python -m skytrack --mock    # offline, simulated traffic around Frankfurt
python -m skytrack --help
```

Mock options: `--mock-count 2000` (load test) and `--mock-outage 20:60` (simulate a
network outage from 20 s to 60 s after launch).

### Blank map?

On some GPUs and drivers the QtWebEngine view stays blank. Disable GPU acceleration:

```sh
QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" skytrack
```

## Data sources

| Source | Notes |
|---|---|
| **adsb.lol** (default) | Free, no key. Please be polite. |
| **airplanes.live** | Non-commercial, **1 request/s**. In December 2026 the API answered unregistered clients with HTTP 403 and asked projects to contact them first. |
| **adsb.fi** | Free open-data API. Please be polite. |
| **OpenSky Network** | Anonymous: 400 credits/day, 10 s resolution, minimum interval 30 s. For 4,000 credits/day, create an API client on opensky-network.org and enter its client ID and secret under *Settings…*. They are stored in plain text in `~/.config/SkyTrack/SkyTrack.ini`. |

The default refresh interval is 5 s. The minimum is 2 s for the ADSBx-style sources and 30 s
for anonymous OpenSky. On HTTP 429, timeouts or network errors, SkyTrack backs off
exponentially (×2, at most 60 s, or longer if the server asks), keeps the last data on the
map, greys it out after 30 s, and recovers on its own.

When you zoom out beyond 250 nm, only a 250 nm circle around the map center is queried.

Map tiles © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
Leaflet © Vladimir Agafonkin (BSD-2-Clause, see `web/leaflet/LICENSE`).

## Development

```sh
pytest                     # parser, backoff, rate limiter, mock, offscreen smoke test
```

The smoke test starts the app with `QT_QPA_PLATFORM=offscreen --mock`, waits 5 s, takes a
screenshot, and fails on any JavaScript console error.

`tools/ui_checks.py` drives the real app offscreen for longer end-to-end checks: clicking,
search and Esc (`interaction`), a simulated outage (`outage`), 2,000 aircraft (`perf`), and a
real source (`live adsb.lol`). The usage is in the file header.

Layout: `skytrack/` (Qt app, poller, sources), `web/` (Leaflet map UI), `tests/`,
`packaging/`.

## License

Copyright © 2026 Nyxel

This program is free software: you can redistribute it and/or modify it under the terms of
the GNU General Public License as published by the Free Software Foundation, version 3.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the [LICENSE](LICENSE) file for details.
