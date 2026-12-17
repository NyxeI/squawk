<p align="center"><img src="packaging/squawk.svg" width="96" alt=""></p>

<h1 align="center">Squawk</h1>

<p align="center">
  <b>Live air traffic on your desktop, on a map or on a radar scope.</b><br>
  For Linux, Windows and the Raspberry Pi. Free community ADS-B data, no account, no API key.
</p>

<p align="center">User manual: <a href="docs/MANUAL.md">English</a> · <a href="docs/ANLEITUNG.md">Deutsch</a></p>

![Map view: aircraft over western Germany, coloured by altitude. The selected Boeing 777 shows the path it has flown, its route to Paris as a dashed line, and its details in the panel on the right.](docs/screenshots/map.jpg)

Squawk shows the aircraft flying near you right now. Click one to see what it is, where it is
going and the path it has flown since takeoff. Switch to the radar view and the same traffic looks
like an air traffic controller's screen. Put an Overwatch pin on your house, and Squawk watches
the sky above it and zooms in on whatever flies over.

The positions come from ADS-B receivers run by volunteers and shared by free community networks
(adsb.fi, adsb.lol, airplanes.live, OpenSky). Squawk needs no account, sends no telemetry, and
asks the servers only for a deliberately blurred area, so they don't learn exactly where you are
looking.

*About the name: a squawk is the four-digit code a pilot sets on the transponder. 7700 means
emergency, and Squawk shows such aircraft in red.*

## Highlights

- **Details for every aircraft:** type, registration, operator, altitudes, speeds, wind and
  outside temperature (as far as the transponder sends them), the likely route, and the flight
  path since takeoff, coloured by altitude.
- **Radar view:** targets with leader lines and data blocks, range rings around the nearest real
  area control centre, on a dimmed map or a black scope.
- **Overwatch:** watches a spot for you and locks on to the closest aircraft, or first to a
  military jet or an emergency if you ask it to.
- **Desktop widget:** the watch circle in a small window in the screen corner, or a
  headset icon at the edge that turns into the widget when a military jet or an emergency comes by.
- **What a squawk means:** hover a code to see who assigns it in that region (UK, Germany,
  Europe, USA).
- **Round screens:** a layout for 720×720 round displays, made for a kiosk on a Raspberry Pi.
- **Private by design:** blurred area queries, proxy and Tor support that fails closed, secrets
  in the system keyring, a locked-down map page.

<table>
  <tr>
    <td width="50%"><img src="docs/screenshots/radar.png" alt="Radar view on a dimmed dark map: green targets with leader lines and data blocks, range rings around Langen ACC, the selected flight highlighted in white."><br>
      <b>Radar view</b> on the dimmed map. Each data block shows callsign, flight level with a
      climb or descent arrow, and ground speed.</td>
    <td width="50%"><img src="docs/screenshots/scope.png" alt="Black radar scope with only coastlines and borders, range rings and bearing lines around Maastricht UAC, green data blocks."><br>
      <b>Black scope:</b> only coastlines and borders, no map tiles downloaded. Here the rings
      centre on Maastricht UAC.</td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/overwatch.jpg" alt="Overwatch: a dashed watch circle east of Frankfurt; the aircraft passing over the pin is tracked and its details are open."><br>
      <b>Overwatch</b> with the whole watch circle in view. It has picked the aircraft passing
      over the pin, which is also inside the 1 km <i>Overhead</i> circle.</td>
    <td align="center"><img src="docs/screenshots/round.png" width="62%" alt="Round screen: the map inside a circle, a menu button at the top, the selected flight's altitude, speed, track and squawk in a band at the bottom."><br>
      <b>Round screen:</b> everything stays inside the circle, and the details fill a band over
      the bottom third.</td>
  </tr>
  <tr>
    <td colspan="2"><img src="docs/screenshots/bar.jpg" alt="The details as a bar along the bottom of the map: callsign CFG5278 and its route from Frankfurt to Paris, then altitude FL247, speed 396 kt, track 24° and squawk 0602 in large type, and under them columns for aircraft, flight, now and position."><br>
      <b>Bottom bar</b> (<i>Settings → Display → Details panel</i>): the details laid out like a
      flight strip, the key figures in large type and one column per section. Edge to edge as
      here, or as a floating card over the map.</td>
  </tr>
</table>

<sub>Screenshots from <code>--mock</code> mode: simulated traffic around Frankfurt, invented
routes. Map © OpenStreetMap contributors.</sub>

## Quick start

```sh
git clone https://github.com/NyxeI/squawk.git && cd squawk
./install.sh        # Linux; for Windows see "Install" below
squawk --mock       # a demo with simulated traffic, no data source needed
squawk              # live traffic from adsb.fi
```

Then drag and zoom the map to your area. Click an aircraft for its details, press `Ctrl+R` for the
radar view, and right-click a spot to place the Overwatch pin (`Ctrl+O` turns it on).

## Features

- Live map. Aircraft icons are rotated to their track and colored by altitude
  (ground grey → orange → green → blue → purple).
- Automatic refresh of the aircraft in the visible area.
- Details panel in sections: aircraft (type and model, weight category, registration, year
  built, operator), flight (callsign, route, squawk), current state (barometric and GPS
  altitude, selected altitude, ground speed, IAS/TAS/Mach, vertical rate, track, wind,
  outside temperature) and position (incl. whether it came from ADS-B or MLAT). Values are
  shown in dual units. What's available depends on the source and the aircraft's
  transponder; OpenSky sends no aircraft type, speeds or weather. Hover a field (dotted
  label) or a badge for a short explanation. The squawk explanation looks the code up for the
  region the aircraft is in (UK, Germany, Europe-wide, USA): for example, which country
  assigns it, or that it is an air ambulance or a firefighting code. The region comes from the
  nearest area control centre, so close to a border it can show the neighbour's meaning.
- The flight path of the selected aircraft since takeoff, colored by altitude with the same
  scale as the icons (legend at the bottom left). It is loaded when you click the aircraft
  and then extended with every update.
- Optional aircraft photo in the details panel, with the photographer's name and a link to
  the photo page (*Settings… → Privacy → Aircraft photos*; **off by default**).
- The likely route of the selected flight: origin and destination airport, airline, remaining
  distance, and a dashed great-circle line on the map. A route that doesn't fit the aircraft's
  position is marked *ROUTE UNCONFIRMED*.
- Search by callsign, registration or ICAO hex (`Ctrl+F`, then Enter).
- Emergency squawks (7500/7600/7700) are shown in red with a pulse.
- **Radar view** (`Ctrl+R` or the toolbar button): an air-traffic-control look. Aircraft are
  radar targets with a leader line (where they will be in one minute), history dots and a
  data block (callsign; altitude in hundreds of feet, climb/descent arrow, ground speed).
  Range rings are centred on the nearest real area control centre (e.g. Langen ACC, Zurich
  ACC, New York Center; Europe and North America, positions approximate to the town) and
  switch as you pan; beyond 800 nm from any centre there are none. In Settings you can choose a dimmed dark map or a
  black scope with only coastlines and borders (no map tiles are downloaded then), and turn
  the rings off. On Linux there is also *Transparent*: coastlines only, and the desktop shows
  through behind the scope (with a compositor such as Hyprland, KDE or GNOME; after a restart). Everything else (panning, search, details, routes) works the same.
- **Overwatch** (`Ctrl+O` or the toolbar button) watches a spot for you, e.g. your home:
  1. Right-click the map where you want the pin. Squawk watches the circle around it
     (the *watch circle*, radius in Settings, default 25 nm).
  2. While the circle is empty the map stays centred on the pin at your current zoom
     (if you drag the map away, it moves back at the next update). When an aircraft
     enters, Squawk zooms in on it, keeps it centred and opens its details. It stays on that
     aircraft until it leaves the circle, then picks the next one or goes back to standby.
     Click (or tap) another aircraft to follow that one instead, even outside the circle;
     click the empty map to let Overwatch choose again. × (or Esc) closes the details and
     Overwatch keeps following the aircraft; they open again for the next one it locks on to.
     With **Centred** on (the ⌖ button under the zoom buttons while Overwatch runs, or the
     checkbox in Settings), the map stays centred on the pin instead: the aircraft is
     still picked and its details open, but Squawk doesn't zoom in or follow it.
     Once you zoom yourself, Overwatch keeps your zoom in every mode and only moves the map;
     toggling ⌖, switching Overwatch off and on or changing *Tracking zoom* lets it pick the zoom again.
  3. To look around freely, switch Overwatch off; the pin stays for next time. The ◎ button
     under the zoom buttons centres the map on the pin without changing the zoom
     (shown only while Overwatch is off; when it is on, Overwatch decides where the map goes).

  In **Settings → Overwatch** you can tune what it picks:
  - **Track first:** tick *Military*, *Fast jet* (ADS-B category A6), *Supersonic*
    (Mach 1 or more; OpenSky doesn't report Mach) or *Emergency*. Such an aircraft in the
    watch circle is tracked instead of the closest one, and a short message says why
    (e.g. "Overwatch: GAF123 military in range"). With nothing ticked, the closest wins.
  - **Inner circles** (up to 4, so 5 circles in all): smaller circles around the same pin,
    each with a name and a diameter in km. The default is *Overhead*, 1 km across, which
    shows what is flying over the pin. Aircraft inside are listed in the Overwatch line at
    the top left with their altitude (e.g. "Overhead: DLH4AB 3,200 ft") and get a dashed
    ring on the map. Distance is measured along the ground, so any altitude counts. Tick
    *priority* and an aircraft in that circle is tracked before everything else, even a
    trigger match (with several priority circles, the smallest wins). Clear a circle's name
    to remove it. Inner circles can't be bigger than the watch circle.
  - Overwatch doesn't load the flight history of the aircraft it picks by default (each one
    would cost 2 of adsb.lol's 500 daily requests); switch it on there, or click the
    aircraft yourself. *Clear the pin* removes the pin.

  Privacy: the pin is stored only in your settings file. Servers see the same blurred area
  as for normal browsing, and the inner circles and triggers cost no extra requests (they
  only look at aircraft already loaded).
- **Desktop widget** (`Ctrl+W` or the toolbar's *Widget* button, needs an Overwatch pin): Squawk shrinks
  to a small square window in the bottom-right corner that shows the whole watch circle, pin in
  the middle, in the app's look (map, or radar on any of its backgrounds). The view never moves or zooms: the aircraft Overwatch tracks is highlighted with its
  trail and route, nothing else is shown. Drag it with the mouse; right-click for its menu
  (*Only on alerts*, *Open full window*, *Quit*). `Ctrl+W` also goes back to the full window (click
  the widget first, so it has the keyboard). Squawk starts the way you left it.
  - **Only on alerts** (`Ctrl+M`, or *Settings → Overwatch → Widget shows*): the widget waits as
    a small headset icon at the right edge of the screen and pops up while an aircraft
    matching *Track first* (military, fast jet, supersonic, emergency) is inside the watch
    circle; 5 s after it leaves, it is the icon again. Click the icon, then `Ctrl+M`, to
    show the widget all the time.
  - *Settings → Overwatch → Widget size*: 160–800 px (default 320).
  - On Windows and X11, Squawk places the widget and remembers where you drag it. On Wayland
    the compositor decides where windows go, so add a window rule. Hyprland (Lua config):

    ```lua
    -- Squawk's desktop widget and its headset icon: floating on every workspace,
    -- not taking the keyboard when they pop up
    hl.window_rule({
        name = "squawk_widget",
        match = { class = "squawk", title = "^Squawk (widget|icon)$" },
        float = true, pin = true, no_initial_focus = true,
    })
    hl.window_rule({
        name = "squawk_widget_corner",
        match = { class = "squawk", title = "^Squawk widget$" },
        move = { "monitor_w-window_w-20", "monitor_h-window_h-20" },
    })
    hl.window_rule({
        name = "squawk_icon_edge",
        match = { class = "squawk", title = "^Squawk icon$" },
        move = { "monitor_w-window_w-8", "(monitor_h-window_h)*0.5" },
        border_size = 0, no_shadow = true, no_blur = true,  -- a round button, no frame around it
    })
    ```

    Other compositors: match the window titles *Squawk widget* and *Squawk icon*.
- Source selector, refresh interval, and the last map view are remembered between launches.
- **Round screen** (*Settings… → Display*), for round displays such as a 720×720 panel in a
  kiosk. The toolbar and status bar are hidden; a ☰ button at the top opens a menu with the
  source, Radar view, Overwatch and Settings. Everything stays inside the circle: the details
  are a solid band over the bottom third (scroll by touch), and a selected aircraft is shown
  above it.
  *Leave round screen mode* in the menu brings the toolbar back.
- **Details panel** (*Settings… → Display*): the selected aircraft's details show in a side
  panel on the right (default) or in a bar along the bottom, about a fifth of the window high
  and laid out like a controller's flight strip: the photo, the callsign and route, the
  altitude, speed, track and squawk in large type, and under them the other details with one
  column per section. The bar runs edge to edge (*full width*) or floats as a card over the
  middle of the map (*floating*, at most 1120 px wide). The round screen keeps its own band.
- **Animations** (*Settings… → Display*, on by default): short transitions when you switch
  Settings tabs, open or close the details panel, or select an aircraft (a ring closes in
  on it). Turn them off on slow hardware such as a Raspberry Pi. They also stay off when
  your system asks for reduced motion, where the web view can see that setting (Windows,
  usually not Linux).

## Install

Requirements: Python 3.9+. Both installers work per user and need no root/admin rights.

### Linux

Needs an X11 or Wayland desktop.

```sh
./install.sh            # installs to ~/.local, adds a menu entry
./install.sh --uninstall
```

`install.sh` creates a virtualenv in `~/.local/share/squawk`. If your system already
provides PySide6 with QtWebEngine (on Arch: `pacman -S pyside6 qt6-webengine`), the venv
reuses it. Otherwise PySide6 is installed from PyPI. The launcher goes to
`~/.local/bin/squawk`.

**Raspberry Pi:** needs a 64-bit OS (`uname -m` shows `aarch64`); PyPI has no PySide6 for
32-bit ARM. On Raspberry Pi OS 11 (bullseye), first run
`sudo apt install python3-venv libxcb-cursor0 libnss3 libxkbcommon-x11-0`. pip then picks
PySide6 6.7, the newest build that runs on bullseye's older system libraries.
Turn off *Settings… → Display → Animations* there: the Pi draws the map in software and
animations come out choppy.

### Windows

Needs Windows 10 or 11 and Python from [python.org](https://www.python.org/downloads/windows/)
(with the `py` launcher). In PowerShell, from the source folder:

```powershell
powershell -ExecutionPolicy Bypass -File install.ps1              # adds a Start menu entry
powershell -ExecutionPolicy Bypass -File install.ps1 -Uninstall
```

`install.ps1` creates a virtualenv in `%LOCALAPPDATA%\Squawk\venv` and installs PySide6 from
PyPI (about 600 MB; Windows has no system Qt to reuse). The Start menu entry runs without a
console window; `%LOCALAPPDATA%\Squawk\squawk.cmd` starts it with log output.

### Platform differences

Everything else (sources, map, radar view, proxy, privacy settings) is the same on both.

| | Linux | Windows |
|---|---|---|
| Installer | `install.sh` | `install.ps1` |
| Python packages | system PySide6 reused if present, else PyPI | always PyPI |
| Menu entry | `.desktop` file + SVG icon | Start menu shortcut + `.ico` |
| Settings file | `~/.config/Squawk/Squawk.ini` | `%APPDATA%\Squawk\Squawk.ini` |
| Settings file protection | mode `0600` (folder `0700`) | per-user folder permissions of `%APPDATA%` |
| Web profile | `~/.local/share/Squawk/Squawk` | `%APPDATA%\Squawk\Squawk` |
| Tile cache | `~/.cache/Squawk/Squawk` | `%LOCALAPPDATA%\Squawk\Squawk` |
| Secrets with `keyring` | Secret Service (KWallet, GNOME Keyring) | Windows Credential Manager |
| Uninstall keeps | `~/.config/Squawk/` | `%APPDATA%\Squawk\Squawk.ini` |
| Throwaway profile | `SQUAWK_PROFILE_DIR=DIR` (or `XDG_*`) | `SQUAWK_PROFILE_DIR=DIR` only |
| Transparent radar background | yes, with a compositor | not available (Qt needs a window without title bar) |
| Desktop widget position, on top | X11: placed by Squawk; Wayland: a compositor rule (see *Desktop widget*) | placed by Squawk, position remembered |

### Running from the source tree

Linux and Windows alike (Windows: `pip install -r requirements.txt` first):

```sh
python -m squawk           # live data (default source: adsb.fi)
python -m squawk --mock    # offline, simulated traffic around Frankfurt
python -m squawk --help
```

Mock options: `--mock-count 2000` (load test) and `--mock-outage 20:60` (simulate a
network outage from 20 s to 60 s after launch).

### Blank map?

On some GPUs and drivers the QtWebEngine view stays blank. Disable GPU acceleration:

```sh
QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" squawk          # Linux
```

```bat
set QTWEBENGINE_CHROMIUM_FLAGS=--disable-gpu                # Windows (cmd), then
%LOCALAPPDATA%\Squawk\squawk.cmd
```

## Data sources

| Source | Notes |
|---|---|
| **adsb.fi** (default) | Free open-data API, 1 request/s, no daily cap. Non-commercial use. |
| **adsb.lol** | Without a key: **500 requests/day per IP**. Squawk reads the remaining quota from the server and slows the refresh so the quota lasts until it resets; the status bar shows the quota and the slower interval. A free API key (enter it under *Settings…*) raises the limit to 1,000/day, or 7,200/day if you feed data to adsb.lol. See https://www.adsb.lol/docs/. |
| **airplanes.live** | Non-commercial, **1 request/s**. In December 2026 the API answered unregistered clients with HTTP 403 and asked projects to contact them first. |
| **OpenSky Network** | Anonymous: 400 credits/day, 10 s resolution, minimum interval 30 s. For 4,000 credits/day, create an API client on opensky-network.org and enter its client ID and secret under *Settings… → API keys*. Without `keyring` they are stored in plain text in the settings file (see *Platform differences*), which only you can read. |

**Flight history:** for adsb.fi, adsb.lol and airplanes.live, the path comes from adsb.lol's
trace API, the only public one of the three. Each selected aircraft costs two requests from
the adsb.lol quota (the full trace lags up to ~15 minutes, so the recent part is fetched too),
and the result is cached for 5 minutes. With OpenSky, the path comes from
OpenSky's `/tracks` endpoint, which uses OpenSky credits. On anonymous OpenSky it can take up
to 10 s to appear.

**Flight route:** ADS-B carries no flight plan, so origin and destination come from
[adsbdb.com](https://www.adsbdb.com), looked up by callsign when you select an aircraft
(one request per callsign, cached in memory for 6 hours, never saved to disk). It is the
*usual* route for that callsign, not a filed flight plan, and can be wrong. Squawk therefore
checks it against the aircraft's position. Only airline-style callsigns (e.g. `DLH400`) are
looked up.

The default refresh interval is 5 s. The minimum is 2 s for the ADSBx-style sources and 30 s
for anonymous OpenSky. On HTTP 429, timeouts or network errors, Squawk backs off
exponentially (×2, at most 60 s, or longer if the server asks), keeps the last data on the
map, greys it out after 30 s, and recovers on its own.

**Aircraft photos** (off by default): *Settings… → Privacy → Aircraft photos* picks
[airport-data.com](https://airport-data.com) or [Planespotters.net](https://www.planespotters.net).
On select, Squawk asks the provider for one thumbnail by ICAO hex, downloads it, and shows it
with the photographer's name and a link to the photo page (opens in your browser). Photos are
kept in memory for 6 hours and never saved to disk. Many private and military aircraft have
no photo. airport-data.com thumbnails are small (200 px wide) and look soft in the panel.

**Zoomed out beyond 250 nm** (Overwatch off), the area sources can't cover the view, so Squawk
shows a sample of world traffic instead, like Flightradar24: a whole-world snapshot from
OpenSky, fetched at most once a minute, thinned to about one airborne aircraft per 40 px of
screen (emergencies and the selected aircraft always stay). Each snapshot costs 4 OpenSky
credits: about 100 minutes zoomed out per day anonymously, about 16 hours with an OpenSky API
client. OpenSky has few receivers far out at sea, so ocean crossings show mostly near the coasts.

Map tiles © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
Leaflet © Vladimir Agafonkin (BSD-2-Clause, see `web/leaflet/LICENSE`).
Coastlines and borders of the black radar scope: Made with [Natural Earth](https://www.naturalearthdata.com/)
(1:50m, public domain), converted by `tools/make_coast.py` into `web/data/coast.js`.
Squawk code meanings (`web/data/squawk.js`, built by `tools/make_squawk.py`, condensed and
reworded): Europe from the EUROCONTROL *SSR Code Allocation List for the ICAO EUR Region*
(CAL), UK from the NATS *UK SSR Code Allocation List* digital dataset, USA from FAA Order
JO 7110.66H (National Beacon Code Allocation Plan), Germany from the DFS *AIP VFR* (ENR 1-19).
Not for operational use: allocations change, and the source versions are listed in the file.
JetBrains Mono © The JetBrains Mono Project Authors, SIL Open Font License 1.1
(`web/fonts/OFL.txt`), bundled for the details panel and radar labels.
Flight routes via [adsbdb](https://github.com/mrjackwills/adsbdb). The route data is the work
of David Taylor, Edinburgh and Jim Mason, Glasgow, and may not be copied, published, or
incorporated into other databases without the explicit permission of David J Taylor,
Edinburgh. Squawk only displays live lookups and doesn't store or redistribute them.
Aircraft photos © their photographers, credited and linked next to each photo; Squawk shows
them only as live lookups and doesn't store or redistribute them.

## Privacy & security

What Squawk sends, and to whom:

| Recipient | When | What |
|---|---|---|
| The selected data source (adsb.fi, …) | every refresh | your IP address and a **blurred area**: the query center snaps to a 0.5° grid (~55 km) and the radius to 25 nm steps, so the server learns roughly which region you look at, not where you zoomed in. With Overwatch on, the area is the blurred circle around the pin instead of the view |
| OpenStreetMap tile servers | when you pan or zoom (not in the black radar scope) | your IP address and the map tiles you view (tiles are cached on disk) |
| OpenSky | while zoomed out beyond 250 nm (Overwatch off), at most once a minute | your IP address only: it asks for the whole world, no area |
| adsb.lol / OpenSky | when you click an aircraft | which aircraft you selected (for its flight history) |
| adsbdb.com | when you click an airliner | its callsign (for the route) |
| airport-data.com or Planespotters.net | when you click an aircraft, **only if photos are switched on** | its ICAO hex (for the photo) |

- The User-Agent is just `Squawk/<version>`; no account, no telemetry, no analytics, no cookies.
  One exception: Planespotters refuses apps that name no contact, so requests to Planespotters
  (and only those) send `Squawk/<version> (+https://github.com/NyxeI/squawk)`. airport-data.com
  gets the plain User-Agent.
- **Proxy:** *Settings… → Privacy → Proxy* routes all API calls and map tiles through a SOCKS5 or HTTP
  proxy, e.g. `socks5h://127.0.0.1:9050` for Tor, or an SSH tunnel (`ssh -D 1080 host`, then
  `socks5h://127.0.0.1:1080`). If the proxy is unreachable or unusable, Squawk stays offline
  rather than connecting directly. SOCKS needs PySocks (Arch: `python-pysocks`). A system-wide
  VPN works too and needs no setting.
- **Secrets** (adsb.lol key, OpenSky client secret) are stored in your system keyring
  if `keyring` is installed (Linux: KWallet, GNOME Keyring or any Secret Service, Arch package
  `python-keyring`; Windows: Credential Manager, included by `install.ps1`); existing
  plain-text secrets are moved there on the next start. Otherwise they stay in the settings
  file (see *Platform differences*), readable only by you.
- *Remember the map position* can be switched off in *Settings… → Privacy*.

Hardening:

- The map page is served from an internal `squawk://app/` scheme that only delivers the files
  in `web/`; the page has **no access to local files**, no cookies, no local storage, and
  cannot navigate away, open windows or request permissions (location, camera, …).
- A strict Content Security Policy blocks inline scripts, `eval` and any network access
  except map tiles. All text from the APIs is length-capped, stripped of control characters
  and HTML-escaped before display.
- HTTPS only, certificates verified, redirects never followed, responses capped at 20 MB.
- The vendored Leaflet is checked against the official 1.9.4 release hashes in the tests.

Report security problems privately, see [SECURITY.md](SECURITY.md).

## Development

```sh
pytest                     # parsers, privacy/hardening, backoff, rate limiter, mock, smoke test
```

The smoke test starts the app with `QT_QPA_PLATFORM=offscreen --mock`, waits 5 s, takes a
screenshot, and fails on any JavaScript console error.

`tools/ui_checks.py` drives the real app offscreen for longer end-to-end checks: clicking,
search and Esc (`interaction`), the radar look (`radar`), the round-screen layout at 720×720
(`round`), a simulated outage (`outage`),
2,000 aircraft (`perf`, and `perf-radar` with `RADAR_BG=dark|black`), attacks
on the page such as hostile API text, file access and navigation (`security`), and a real
source (`live adsb.lol`). The usage is in the file header. Mode `readme` checks nothing; it
stages the scenes for the screenshots above and saves them (`… readme docs/screenshots`).

Project status, findings about the data sources, and open items: [STATUS.md](STATUS.md).

Layout: `squawk/` (Qt app, poller, sources), `web/` (Leaflet map UI), `tests/`,
`packaging/`.

## License

Copyright © 2026 Nyxel

This program is free software: you can redistribute it and/or modify it under the terms of
the GNU General Public License as published by the Free Software Foundation, version 3.

This program is distributed in the hope that it will be useful, but WITHOUT ANY WARRANTY;
without even the implied warranty of MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.
See the [LICENSE](LICENSE) file for details.
