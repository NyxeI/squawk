# Squawk: User Manual

*[Deutsche Version](ANLEITUNG.md)*

Squawk shows live which aircraft are flying right now, on a map or as on an air traffic
controller's radar screen. Labels from the app are set in *italics* here.

![Map view with a selected aircraft and its details](screenshots/map.jpg)

## How it works

Most aircraft constantly broadcast their position, altitude and speed by radio (ADS-B).
Volunteers receive these signals and share them on the internet for free. Every few seconds Squawk
asks there for the aircraft in the visible part of the map. All you need is an internet
connection, no account and no receiver.

Not every aircraft shows up: some don't send a position, and near the ground or over the sea there
are often no receivers. Squawk is not meant for navigation.

## Using the map

| Action | Mouse and keyboard | Touch screen |
|---|---|---|
| Move the map | drag | swipe |
| Zoom | mouse wheel or **+** / **−** | two fingers or **+** / **−** |
| Open an aircraft's details | click | tap |
| Close the details | **×** or `Esc` | **×** |
| Explanation of a field with a dotted line | hover over it | tap |
| Place the Overwatch pin | right-click | long press |
| Search for an aircraft | `Ctrl+F`, type, `Enter` | search box at the top |
| Radar view on/off | `Ctrl+R` | *Radar view* |
| Overwatch on/off | `Ctrl+O` | *Overwatch* |
| Desktop widget on/off | `Ctrl+W` | *Widget* |

You can search by callsign (e.g. `DLH400`), registration (e.g. `D-ABCD`) or ICAO hex, also outside
the visible part of the map (limited with OpenSky as the data source).

## Colours and symbols

| Colour | Meaning |
|---|---|
| Orange → yellow → green → blue → purple | altitude, from 0 ft to 40,000 ft (12,000 m) and above |
| Grey | on the ground, altitude unknown, or no new signal for 30 seconds |
| Red, pulsing | emergency |

The symbols distinguish large jets, jets, light aircraft and helicopters. A small rectangle is an
airport vehicle.

For the selected aircraft, the solid line shows the path flown since takeoff and the dashed line
shows the likely route.

## Aircraft details

Squawk shows only what the aircraft sends and the data source provides.

| Field | Meaning |
|---|---|
| *Type*, *Category* | aircraft type, size class |
| *Registration*, *Built*, *Operator* | registration, year built, operator |
| *ICAO hex* | the aircraft's fixed radio address |
| *Callsign* | callsign of the flight |
| *From*, *Via*, *To*, *Airline* | origin, stopover, destination, airline |
| *Remaining* | direct distance to the destination |
| *Squawk* | four-digit code assigned by air traffic control |
| *Altitude*, *GPS altitude* | altitude by air pressure, altitude by GPS |
| *Selected alt.* | altitude set on the autopilot |
| *Ground speed* | speed over the ground |
| *Airspeed* | speed through the air: indicated (IAS), true (TAS), Mach (M) |
| *Vertical rate* | climb ↑ or descent ↓ |
| *Track* | direction of flight (0° = north, 90° = east) |
| *Wind*, *Outside temp.* | wind and outside temperature at the aircraft, calculated |
| *Position*, *Position from* | coordinates and how they were determined |
| *Last seen* | time since the last signal |
| *Flight path* | since when the flight path is known |
| *Source* | data source |

The route is the *usual* one for this callsign, not a flight plan. It can be wrong.

**Badges:** *MILITARY*, *ON GROUND*, *STALE* = data out of date, *ROUTE UNCONFIRMED* = the route
doesn't fit the position.

**Emergency codes:** 7500 = hijacking (*HIJACK*), 7600 = radio failure (*RADIO FAILURE*),
7700 = general emergency (*EMERGENCY*).

**Units:** 1 ft = 0.3 m · 1 kt = 1.85 km/h · 1 nm = 1.85 km ·
FL350 = 35,000 ft ≈ 10,700 m

## Radar view

![Radar view with data blocks and range rings](screenshots/radar.png)

A data block stands next to each aircraft:

```
DLH4AB        callsign
120↑ 250      altitude in 100 ft (here 12,000 ft), climbing, 250 kt
```

- *GND* = on the ground, `---` = altitude unknown.
- The line shows where the aircraft will be in one minute. The dots are its last positions.
- White = selected, red = emergency, grey-green = on the ground or out of date.
- The rings show the distance in nm from the nearest area control centre. They exist only in
  Europe and North America.
- Zoomed far out, the data blocks disappear.

## Overwatch

Overwatch watches a place, for example your home, and automatically shows what is flying there.

![Overwatch tracking an aircraft in the circle around the pin](screenshots/overwatch.jpg)

1. Find the place on the map and set the pin: right-click or long press.
2. Switch on *Overwatch*.

There is a dashed circle around the pin. While it is empty, Squawk waits (*Standby*). When something
flies in, Squawk zooms in on the closest aircraft, follows it and opens its details. When it leaves
the circle, the next one takes its turn. The box with *Tracking …* shows the tracked aircraft, its
distance from the pin and its altitude.

- **Follow another aircraft:** click or tap it (*Following your pick*). Tap the empty map to let
  Overwatch choose again.
- **Hide the details:** with **×**. Overwatch keeps running and opens them for the next aircraft.
- **Your own zoom:** once you zoom yourself, Overwatch keeps that zoom.
- **Move the map freely:** switch Overwatch off. The pin stays saved.
- **Move the pin:** set it again at the new place.

Once a pin is set, another button appears below the zoom buttons:

| Button | Visible | Effect |
|---|---|---|
| Dot in a dashed circle | Overwatch off | centre the map on the pin |
| Circle in a frame | Overwatch on | the map stays on the pin instead of following the aircraft |

### Desktop widget

The toolbar's *Widget* button (or `Ctrl+W`) shrinks Squawk to a small window in the bottom-right corner of the
screen (it needs a pin). It shows the whole watch circle with the pin in the middle, in the same look
as the app (map or radar view); the map doesn't move or zoom. The aircraft Overwatch tracks is highlighted with its path and route.

- **Move it:** drag it with the mouse.
- **Menu:** right-click it: *Only on alerts*, *Open full window* (back to the normal window),
  *Quit*.
- **Back with the keyboard:** click the widget or the headset icon, then press `Ctrl+W`.
- **Only on alerts** (`Ctrl+M`): the widget waits as a small headset icon at the right edge of the
  screen. It pops up while an aircraft ticked under *Track first* (e.g. military or an emergency)
  is inside the circle, and becomes the icon again 5 s after it has left. Click the icon, then
  press `Ctrl+M` to show the widget all the time.
- Squawk starts the way you left it: as a widget or as the normal window.
- On Linux with Wayland (e.g. Hyprland), the desktop decides where windows go: without a window
  rule the widget appears in the middle of the screen, with a frame. The README has the rule.

## Menus

### Toolbar and status bar

| Element | Function |
|---|---|
| *Source* | data source |
| *Refresh* | time between two requests in seconds |
| Search box | search for an aircraft |
| *Radar view* | radar view on/off |
| *Overwatch* | Overwatch on/off |
| *Widget* | Squawk as a small window in the screen corner ([Desktop widget](#desktop-widget)) |
| *Settings* | settings |

The status bar at the bottom shows the number of aircraft, the data source, the last update and, if
limited, the remaining requests (*quota*).

### Round display

<img src="screenshots/round.png" width="360" alt="Round display: menu button at the top, details at the bottom">

In round screen mode the **☰** button at the top replaces the toolbar. The menu contains *Source*,
*Radar view*, *Overwatch*, *Settings* and *Leave round screen mode*. The details are in the bottom
third and scroll by swiping. There is no search box and no *Refresh* here.

> **Caution:** *Leave round screen mode* asks first. On a round display, choose *Stay*: most of the
> toolbar is then outside the visible area, including *Settings*. How to get back is described under
> [Troubleshooting](#troubleshooting).

### Settings

*Save* stores the changes, *Cancel* discards them. Scroll long pages with the bar on the right edge.

**Display**

| Setting | Meaning |
|---|---|
| *Look* | *Map* or *Radar scope* (radar view) |
| *Radar background* | *Dark map*, or *Black* = only coastlines and borders, or (Linux only) *Transparent* = coastlines over your desktop; takes effect after a restart |
| *Range rings* | distance rings in the radar view |
| *Details panel* | details on the right (*Side panel*), as a bar at the bottom (*full width*) or as a floating card (*floating*) |
| *Round screen* | round screen mode |
| *Animations* | animations, better off on a Raspberry Pi |

**Overwatch**

| Setting | Meaning |
|---|---|
| *Watch radius* | radius of the circle in nm (default 25 nm ≈ 46 km) |
| *Tracking zoom* | zoom while tracking, 8 to 15, higher = closer (default 11) |
| *View: Centred* | the map stays on the pin instead of following the aircraft |
| *Flight history* | also load the flight path of automatically chosen aircraft (uses adsb.lol requests) |
| *Track first* | priority for *Military*, *Fast jet* (fighters and other high-performance aircraft), *Supersonic*, *Emergency* |
| *Inner circles* | up to four smaller circles around the pin with a name and diameter. Aircraft inside are listed by name. *Priority* = tracked before everything else. Clear the name to remove the circle |
| *Clear the pin* | delete the pin |
| *Widget size* | diameter of the desktop widget in pixels (default 320) |
| *Widget shows* | *Always*, or *Only for Track first aircraft* (the headset icon in between; `Ctrl+M`) |

**API keys:** optional. Free keys for adsb.lol and OpenSky raise the number of requests allowed.

**Privacy**

| Setting | Meaning |
|---|---|
| *Proxy* | connect to the internet through a proxy, e.g. Tor. Empty = direct. Takes effect after a restart |
| *Aircraft photos* | photos in the details (default: off). The photo service learns which aircraft you selected |
| *Map position* | remember the map position for the next start |

The data source learns only the approximate region, not the exact view. The pin is stored only on
the device. All details are in the [README](../README.md#privacy--security).

## Data sources

| Source | Note |
|---|---|
| *adsb.fi* | default and recommended, no daily limit |
| *adsb.lol* | 500 requests a day. When they run low, Squawk asks less often |
| *airplanes.live* | currently refuses Squawk most of the time (as of December 2026) |
| *OpenSky* | at most every 30 seconds, limited daily quota, fewer details |

Except with OpenSky, the flight path always comes from adsb.lol and counts as two requests per
selected aircraft towards its daily limit.

## Troubleshooting

| Message or problem | Cause and solution |
|---|---|
| Red message *⚠ … showing last known data* | Internet or data source not reachable. Squawk keeps trying by itself. If the message stays: check the internet connection, then choose another *Source* |
| *Zoomed out — showing a sample …* | Zoomed far out, Squawk shows only a sample of world traffic, updated once a minute. Zoom in |
| *Zoomed out — showing 250 nm …* | Overwatch loads only the area around the pin. Zoom in or switch Overwatch off |
| *Right-click the map to place the Overwatch pin* | There is no pin yet: right-click or long press |
| *Not currently tracked* | The aircraft you searched for is not being received right now |
| *proxy not usable — offline* | Correct or clear the proxy under *Settings → Privacy*, then restart |
| No aircraft, no message | Move the map or zoom out. With Overwatch: increase *Watch radius* |
| Map keeps jumping back | Overwatch is on. Switch it off to move freely |
| Map stays blank | Start Squawk like this: `QTWEBENGINE_CHROMIUM_FLAGS="--disable-gpu" squawk` |
| Left round screen mode on a round display | Enter the following command in a [terminal](#raspberry-pi), then restart |

```sh
sed -i 's/^round=false/round=true/' ~/.config/Squawk/Squawk.ini
```

Without a keyboard on the Pi: log in from another computer with `ssh name@raspberrypi.local`
(`name` = your user name, `raspberrypi` = the Pi's host name; SSH must be enabled on the Pi),
enter the command above, then restart with `sudo reboot`.

## Raspberry Pi

For the following steps you need a keyboard and a terminal. If Squawk runs full screen without a
desktop, `Ctrl+Alt+F2` opens a terminal where you log in with your user name and password.
`Ctrl+Alt+F1` usually takes you back.

| Task | Command |
|---|---|
| Set up Wi-Fi | `sudo raspi-config` → *System Options* → *Wireless LAN* |
| Restart | `sudo reboot` |
| Shut down | `sudo poweroff`, then wait until the green LED stays off before you disconnect the power |

Don't just disconnect the power while it is running: that can damage the memory card.

## Installation and update

Requirements on Linux: Python 3.9 or newer and a graphical desktop, on a Raspberry Pi also a 64-bit
system. The [README](../README.md#install) describes the extra packages needed and the installation
on Windows.

```sh
git clone https://github.com/NyxeI/squawk.git
cd squawk
./install.sh
```

Then start Squawk from the application menu or with `squawk`. `squawk --mock` starts a demo with
invented aircraft that needs no data source.

**Update:** run this in the `squawk` folder, then restart Squawk. Your settings are kept.

```sh
git pull && ./install.sh
```

**Uninstall:** `./install.sh --uninstall`
