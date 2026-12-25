# Squawk — project status

Last updated: **2026-12-17** (Ctrl+W switches to the desktop widget and back; before that, 2026-12-16: desktop widget merged into `main`, not pushed, installed locally; see below; before that, merged into `main` and pushed: transparent radar background, review fixes, map tiles after an outage; not released yet; before that 2026-12-09, release v0.8.0: details as a bottom bar laid out like a flight strip, zoomed-out world sample from OpenSky, pin centring keeps the zoom, opaque Settings dropdowns, × closes the details with Overwatch on; before that release v0.7.3: a changed Tracking zoom ends the user's zoom; before that release v0.7.2: Overwatch keeps the user's zoom, subtle animations, route lookup for aircraft missing from the last poll, README intro + screenshots; before that release v0.7.1: Settings window rebuilt as tabs; before that release v0.7.0: round screen, Pi support, Overwatch Centred + ◎ ⌖ buttons, grayscale controls; its last parts were the review fixes: ⌖ keeps a tapped pick, round-screen Centred/overlay fixes, menu font, history cache, page crash reload, dead code removed; before that UI polish: one overlay style incl. Settings window, dark radar chrome, round key figures; Overwatch *Centred* option; before that ◎ centre-on-pin button, shown only with Overwatch off; before that icon direction without track + Overwatch follows a tapped aircraft, commit 52a053c; round-screen mode + standby re-centring, commit d29ad28; Raspberry Pi OS bullseye support, commit 27b1efe; release v0.6.1: Overwatch inner circles + triggers; before that v0.6.0: Overwatch mode and regional squawk meanings; before that v0.5.0, hover explanations in the details panel; the 3D work is stashed as `stash@{0}` "view-3d wip 2", restore with `git switch view-3d && git stash pop`). Before that: 2026-12-03, fifth session (details panel, altitude trail, photos; release v0.4.0). Version **0.8.0**, public remote
https://github.com/NyxeI/squawk. Releases: **v0.1** (MVP + flight routes) and **v0.2.0**
(privacy & hardening, merged from branch `hardening`), **v0.3.0** (radar view, Windows support), **v0.3.1** (`squawk://` exact-path rule, found by Windows CI),
**v0.4.0** (more aircraft details, altitude-coloured trail, optional photos), **v0.5.0** (field explanations on hover, recent trace + smoothed trail), **v0.6.0** (Overwatch, squawk meanings per region), **v0.6.1** (Overwatch inner circles + triggers), **v0.7.0** (round screen, Raspberry Pi OS bullseye, Overwatch Centred and ◎ ⌖ buttons, grayscale controls, review fixes), **v0.7.1** (Settings window in tabs), **v0.7.2** (Overwatch keeps the user's zoom, subtle animations, route lookup fix), **v0.7.3** (a changed Tracking zoom ends the user's zoom), **v0.8.0** (details as a bottom bar / flight strip, zoomed-out world sample, pin centring keeps the zoom, opaque dropdowns, × with Overwatch).

## Where things stand

The MVP from `SPEC.md` (milestones 1–8) is built, verified and committed. Phase 2 has not been
started. The user has run the app and said it "looks good already".

| Area | State |
|---|---|
| Map, rotated icons by category, continuous altitude colors, emergency pulse | done |
| Sources: adsb.fi (default), adsb.lol, airplanes.live, OpenSky (anonymous + OAuth2), mock | done |
| Poller: interval, view-based queries, 0.5 s debounce, 250 nm cap + notice | done |
| **Zoomed-out world sample** (FR24-style): past 250 nm with Overwatch off, an OpenSky whole-world snapshot (≤ 1/min, 4 credits), thinned to one airborne aircraft per 40 px cell (`thin_world`) | done 2026-12-09, released in v0.8.0 |
| Details panel (dual units), selection, Esc / empty-click deselect, hover tooltip | done |
| **Details as a bottom bar** (full width or floating card; laid out like a flight strip) | done 2026-12-09, released in v0.8.0 |
| Trail during the session + **flight history since takeoff**, loaded on select | done (beyond spec) |
| Search (hex / callsign / registration), "Not currently tracked" | done |
| Errors: backoff ×2 up to 60 s (Retry-After honored), stale greying after 30 s, auto-recovery | done |
| **Quota pacing** from rate-limit headers; quota shown in status bar | done (beyond spec) |
| Settings: source, interval per source, last view, window geometry, adsb.lol key, OpenSky client | done |
| install.sh (venv, launcher, .desktop, icon, `--uninstall`), README, GPL-3.0 license | done |
| **Flight route** (origin → destination, airline, remaining distance, map line, plausibility) | done 2026-12-03 |
| Security: navigation locked to local page; settings file 0600, folder 0700 | done |
| **Radar view** (ATC look: targets, leader lines, data blocks, history dots, range rings around the nearest real area control centre; dark map or black scope with Natural Earth coastlines), `Ctrl+R` + Settings | done 2026-12-03, released in v0.3.0 |
| Details panel restyled after user feedback ("less AI generated"): flat black, white text, bundled JetBrains Mono (OFL), same in both looks | done 2026-12-03, released in v0.3.0 |
| **Windows support** next to Linux: `install.ps1`, Start menu `.ico`, taskbar ID, no chmod on Windows, `SQUAWK_PROFILE_DIR`, Windows-path refusal in `squawk://`, `.gitattributes`, CI matrix Linux + Windows, README platform table | done 2026-12-03, released in v0.3.0, **not yet run on Windows** |
| **Privacy & hardening** (branch `hardening`): blurred area queries, UA without URL, proxy (fail closed), no cookies/storage/permissions, `squawk://` page without file access, CSP, HTTPS-only/no redirects/20 MB cap, input caps, keyring secrets, remember-position toggle, SECURITY.md | done 2026-12-03, released in v0.2.0 |

## Desktop widget (2026-12-16, branch `desktop-widget`, merged into `main` 2026-12-16, not pushed)

- User wish: Squawk as a desktop toy, a small window in the screen corner showing exactly
  the Overwatch watch circle; always on, or passive (pops up for military / emergencies). Interview
  decisions: one app that switches modes (one poller, no extra requests); Settings option +
  **Ctrl+M** for passive ↔ always; passive = a small **headset icon** (ATC theme) at the right
  edge, vertically centred; pop-up on Overwatch's *Track first* triggers inside the circle,
  **hidden 5 s after** the last one leaves; adjustable diameter (160–800 px, 320); the view
  **never moves or zooms** (target highlighted with trail + route line, no details, status or
  toasts: "only look nice"); same look as the app; widget bottom-right 20 px from the edges.
  First built round (CSS `clip-path` + `setMask`); after seeing it, the user switched to a
  **square** window ("shown as a square anyway"): the watch circle still fills it edge to edge,
  map solid, radar on any background as in the full app. The headset icon stays round.
- Code: `squawk/widget.py` (`Floating` → `WidgetWindow`, `IconWindow`; `squawk/icons/headset.svg`
  hand-drawn), `MainWindow.set_widget_mode()` / `_show_widget_or_icon()` / `_widget_menu()` /
  `start()`, `widget_alerts()` (Python copy of `OW_TRIGGERS`, so it works while the page is
  hidden), `widget/*` settings, two rows in Settings → Overwatch, toolbar *Widget*, right-click
  menu *Only on alerts* / *Open full window* / *Quit*. Page: `body.widget`, `setWidget()`,
  `fitCircle()` (`zoomSnap` 0, interaction off, credit without prefix). While a passive widget is
  hidden, `_on_selected` skips route/photo/history lookups.
- Spike first (on the user's Hyprland 0.57.2): moving the live `QWebEngineView` into a new frameless
  translucent window and back works (both looks, transparent radar too); Hyprland floats the
  fixed-size window by itself; `startSystemMove()` drags it. Found on the way: an app-wide event
  filter segfaults PySide 6.12 (now on the view's focus proxy); the first fit was swallowed by the
  lock-on zoom animation (display flag now goes first); leaving didn't reset `disp.widget` (the
  key is now always sent).
- Hyprland: tested with runtime rules (`hyprctl eval`) first: float, pin, no initial focus,
  `move` bottom-right / right edge. Static rules apply again on every pop-up (each Qt `show()`
  maps a new toplevel). Then, on the user's OK, added to `~/.config/hypr/hyprland.lua` after
  `squawk_constant_opacity`: widget opacity 1.0 (map solid), the user's normal frame/shadow/blur
  (blurred desktop behind the transparent radar, as in the full app); the icon without frame,
  shadow and blur. The square version under these saved rules was not looked at on the desktop
  (offscreen checks only). README has the generic rule.
- Checks: pytest 113 (+2: `widget_alerts`, widget settings round trip); new `ui_checks widget`
  (12 checks: refused without a pin, page in the 320 px window, only the map,
  whole watch circle fitted and centred, tracks with trail, right-click menu without placing a
  pin, view still across polls, Ctrl+M → icon, trigger pops it up and tracks it, icon again
  ~5 s later, always-on again, full window restored) passes on Python 3.14/Qt 6.12 and on
  Python 3.9/PySide6 6.7.3; `round`, `radar` pass; `interaction` passes, apart from the two known
  flaky Overwatch checks (one run each); ruff clean. In CI the `widget` mode runs with `round` and
  `security`. On the real desktop with `--mock`: widget in the corner, icon at the edge, pop-up at a
  passing mock military aircraft and back to the icon ~5 s after it left.
- Not checked: X11, Windows (CI offscreen only), the Pi. Positions are remembered only on
  X11/Windows.
- Left out: global hotkey (Wayland has none for apps), clicks on aircraft in the widget, details in
  the widget, sound or desktop notifications.
- 2026-12-17 (branch `widget-hotkey`, merged into `main`, not pushed, installed locally): **Ctrl+W** switches full window ↔ widget (`widget_action`),
  from the widget or icon once it has the keyboard (click it). Not on the round screen, which has no widget entry.

## Transparent radar background (2026-12-16, branch `see-through-radar`, merged into `main` 2026-12-16)

- User wish: the radar view see-through like kitty on Hyprland/HyDE, UI solid. Decided: a third
  radar background *Transparent (coastlines only)*, fully clear (no tint, no opacity setting),
  Linux only (Windows needs a frameless window), the user's Hyprland `active_opacity 0.92` stays.
- Spike on Hyprland (Qt 6.12, Wayland): `WA_TranslucentBackground` + `page.setBackgroundColor(Qt.transparent)`
  before the first `show()` shows the blurred wallpaper through the page, chrome stays solid.
  Set after showing (also `hide()/show()`, also a destroyed+recreated native window): page stays
  opaque. So the choice takes effect at the next start; until then the page gets `black`
  (`MainWindow._display()`), and Settings/status bar say "after a restart".
- With a translucent window, the map look's toolbar/status bar get `background: palette(window)`
  (they paint none of their own there). `bg-clear` = `.radar.bg-clear #map { background: transparent }`;
  `blackScope()` covers it (no tiles, coastlines + credit).
- Checked: pytest 111; `ui_checks radar` (3 new steps: fallback before restart, clear map, chrome
  background) and `interaction` pass; on the real Hyprland desktop with `--mock` and a throwaway
  profile: radar transparent (wallpaper visible), map look opaque with solid chrome.
  Not checked: KDE/GNOME, X11, the Pi.
- Hyprland's `active_opacity`/`inactive_opacity` (user: 0.92/0.80) still apply to everything Squawk
  draws, so the UI got more solid on hover (focus follows mouse); the clear background is unaffected.
  kitty changes too, barely visible (measured). User's fix, outside the repo: a window rule in
  `~/.config/hypr/hyprland.lua`, `match = { class = "squawk" }, opacity = "0.80 override 0.80 override"`.

## Review fixes (2026-12-16, branch `review-fixes`, merged into `main` 2026-12-16)

User asked for a review (code quality and features), then picked all four fix groups and smooth
movement (as a setting, off by default; branch `smooth-movement`, see below). One commit per group:
- **Cleanup:** `squawk/dialog.py` now holds `SettingsDialog` and the Qt styling (`TOKENS`,
  `overlay_style`, `_qss`, `chrome_qss`, `mono_family`), moved unchanged from `app.py`.
  `SettingsDialog.save()` writes every field, `MainWindow._apply_settings()` applies them.
  `MainWindow.call("fn", *args)` replaces the hand-built `App.fn(json.dumps(…))` strings. ruff
  (default rules, pinned in `pyproject.toml`) runs in CI; it found unused imports only.
- **Poller bugs:** (1) a failed world snapshot shared the area source's backoff: with the OpenSky
  credits used up (429, Retry-After of hours), zooming back in froze the adsb.fi map until then;
  and a world success cleared an adsb.lol 429 backoff. Now `world_backoff` is separate and
  `Backoff.until` holds the retry time (`next_at` is gone). (2) Every Settings save rebuilt the
  source (new limiter and quota, backoff cleared, a request at once, even during a 429). Now only a
  new adsb.lol key or OpenSky login does; an Overwatch change refetches within spacing and backoff.
  Both reproduced first with new `interaction` checks (failed before the fix).
- **Kiosk/touch:** *Leave round screen mode* asks first (Leave / Stay; manuals updated). Settings
  tabs scroll by finger drag (`QScroller`, touch only, so the mouse behaves as before). Text selected
  in the details survives the 1 s refresh (copying the hex etc.). The route cache drops expired
  entries; `Page.js_errors` keeps the last 100.
- **CI:** a third job on the Pi's stack (Python 3.9, PySide6 6.7.3); all jobs also run `round` and
  `security`. **Not run on GitHub yet** (nothing pushed); `security` has never run on Windows.
- Checks: pytest 110; `interaction`, `round`, `outage`, `security` pass on Python 3.14/Qt 6.12, and
  pytest, `interaction`, `round` in a uv venv with Python 3.9 + PySide6 6.7.3. The known flaky
  "overwatch locks on … centred" failed once in five `interaction` runs (`off` 250 px), as before.
- Not chosen this time, still open: the flaky Overwatch check (below), branch cleanup (`details-bar`,
  `feature/overwatch` merged; `view-3d` stashes), filters, follow mode, aircraft list, ETA,
  dashed trail gaps, packaging.

## Map tiles after an outage (2026-12-14, branch `tiles-after-outage`, merged into `main` 2026-12-16)

- Leaflet never asks again for a tile that failed, so after a start without network the planes came
  back on a blank map until someone moved it. `tiles.on("tileerror")` now sets `tilesFailed`, and
  `setError(null)` (first successful poll after an error) redraws the tile layer once.
- Check in `ui_checks outage`: "failed map tiles are loaded again" (24 of 24 stayed blank before).
  pytest 109, `interaction` and `outage` pass.
- Found while making **round-wifi** (https://github.com/NyxeI/round-wifi, next to this folder), the
  Wi-Fi setup screen for the Pi kiosk. Separate on purpose: no shared code, files or settings. Both
  were run together on a virtual 720×720 screen under matchbox; not on the Pi yet.

## User manual, English and German (2026-12-13)

- `docs/MANUAL.md` and `docs/ANLEITUNG.md`, same content, linked from the README: for end users, no
  setup specific to one device. They quote UI labels and messages: update both when those change.
- Touch checked offscreen with synthetic touch events on the round screen, Qt 6.12 and 6.7.3: long
  press places the Overwatch pin, tap selects, tap on a field shows its explanation, pinch and drag
  work. Not tried on a real touch screen.
- *Leave round screen mode* on a round 720×720 display is a trap: the toolbar's *Settings*
  (x = 671, y = 21) is outside the circle, so there is no way back by touch. The manual warns and
  gives the INI fix (`round=true`). Since 2026-12-16 it asks first (review fixes).
- The Settings tabs didn't scroll by dragging the content; fixed 2026-12-16 (`QScroller`).
- 2026-12-25: troubleshooting also gives the SSH way back to round screen mode (`ssh name@raspberrypi.local`,
  the same `sed`, `sudo reboot`). The German PDF (`~/Dokumente/Squawk-Bedienungsanleitung.pdf`, not in the
  repo) is printed from `ANLEITUNG.md` with QtWebEngine `printToPdf`; the script lived in the scratchpad.

## Details panel as a bottom bar (2026-12-09, released in v0.8.0)

- User asked for a setting to show the details in a band along the bottom (like the round
  screen's, but about a quarter of the window or less), photo on the left, details scrolling
  beside it, as full width or floating. User chose: floating = inset card (10 px gap), and the
  work on its own branch; the open world-sample work went to `main` first (6ec46c5).
- Settings → Display → *Details panel*: `display/details` = `side` (default) / `bar` / `float`
  → `display()["details"]` → `setStyle()` sets `body.bar` (+ `body.bar-float`), never with
  the round screen.
- First version (photo left, the side panel's table scrolling beside it) got "floating bar a
  bit too wide, design not quite there yet". Redesigned with the frontend-design skill as a
  **flight progress strip**, kept in the panel's existing look (ink, rules, JetBrains Mono):
  CSS grid of photo | callsign + route | key figures (`#p-now`, the round screen's Alt / Speed /
  Track / Squawk, 20 px) over the other fields, with one column per section (Aircraft, Flight,
  Now, Position) that scroll together with their titles pinned. The route disclaimer runs along
  the bottom. Floating = a centred card, at most 1120 px, with a shadow. Height `max(170px, 22vh)`.
  `showDetails()` now writes one `<tbody>` per section (the side panel looks the same; its
  section rule moved to `tbody + tbody tr.sec`). Tried and dropped: sideways-flowing columns
  (`column-fill: auto`): ~21 columns of 2–3 rows at a 728 px window.
- **× did nothing with Overwatch on** (user saw it in the full-width bar; it was every layout):
  `deselect()` makes Overwatch pick again, i.e. the same aircraft. × and Esc now go through
  `closeDetails()`: with Overwatch tracking the selection, it closes the details silently
  and keeps the target, so they reopen only on a new lock-on or a tap. The empty-map tap
  still means "pick again". × title now "Close (Esc)". Check: "× with Overwatch on".
- Map credit (OSM licence), legend and toast move up while the bar is open. With the floating
  card, legend and map credit stay at the bottom where the card leaves the corners free (user:
  the legend was "floating in the air"): media queries at 1640 / 1860 px window width,
  = 1120 + 2 × (legend 252 px / credit ≤ 360 px + 8 px); `interaction` checks 1280 and 1920 px. `select()` pans an
  aircraft clicked under the bar into view (`panInside`) and resets the fields' scroll; the hover
  explanation shows above the bar.
- **Settings dropdowns were see-through** on the user's desktop (Hyprland, qt6ct + Kvantum theme
  "wallbash": `composite`, `popup_blurring`): Kvantum drew combo pop-ups menu-like in its own
  colours. `_qss()` now forces a plain list and paints the pop-up window and the highlight itself
  (also the radar toolbar's source box). Checked offscreen with `QT_STYLE_OVERRIDE=kvantum`
  (colours; translucency can't show offscreen): same as Fusion now. **Not seen on the real
  desktop yet.**
- Checks: pytest (display round-trip incl. `details`); `interaction` +8 (edge to edge and
  18–26 % high; photo | callsign | figures in one row; section columns side by side that scroll
  with pinned titles; route credit at the bottom; map credit above; tooltip above the bar;
  floating centred ≤ 1120 px), shots `1d-bar`, `1e-bar-scrolled`, `1f-bar-float`.
- **Flaky since the world-sample commit (not caused by the bar):** in `interaction`, v0.7.3
  passes both Overwatch checks; 6ec46c5 fails "overwatch locks on … centred" (2/2, `off`
  250–380 px), and this branch instead fails "standby: the user's zoom stays" (2 of 4 runs).
  The world-sample steps zoom back to 8 before Overwatch starts, so the lock-on zoom to 11 is
  now animated (≤ 4 levels) instead of instant from zoom 5; likely the known "Leaflet drops a
  `setView()` during a zoom animation" race. Could be a real bug when Overwatch starts from a
  zoom of 7–10. Not investigated yet.
- After the release: GitHub release pages written for v0.7.2 and v0.7.3 (tags existed, pages
  didn't); README screenshots regenerated, plus `bar.jpg` in the gallery. The `readme` mode
  now sets the circle-fitting zoom before the Overwatch shot (Centred keeps the zoom).
- Left out: a collapse button for the bar;
  the radar ring legend (bottom left) is under the open bar.

## Pin centring keeps the zoom (2026-12-09, released in v0.8.0)

- User: centring on the pin should only centre it, never set a zoom. `fitPin()` (standby,
  Centred, ◎) now pans the pin to the centre (round screen + band: above the band, via
  `viewCentre`) at the current zoom; the circle-fit zoom is gone. Lock-on still zooms to
  *Tracking zoom*. Settings note and README updated.
- Checks: the "whole watch circle in view" checks now test pin centred + zoom kept (⌖ on,
  standby, ◎ at zoom 12, round + Centred: pin above the band).

## Overwatch keeps the user's zoom (2026-12-07, released in v0.7.2; Tracking zoom fix in v0.7.3)

- User: with Centred on, zooming in was undone at every refresh. `fitPin()` re-fitted the circle
  zoom on each `overwatchStep()` (Centred and standby), and every lock-on jumped to `ow.zoom`.
  User decision: "your zoom sticks". Overwatch picks the zoom until the user zooms, then only
  pans. A mode change (⌖ toggled, Overwatch off/on, pin/radius/circles/triggers or Tracking
  zoom changed) hands zoom back. A Settings save that changes nothing keeps it.
- JS: `ow.userZoom`, `owZoom` (the zoom Overwatch last set) and `owZoomTo(z)`, used by `fitPin()`,
  lock-on and ⌖ off. A `zoomend` with a different zoom while Overwatch is on counts as the
  user's (wheel, buttons, pinch, search `focus()`). Known limit (`shortcut:` comment): a zoom
  that Leaflet drops mid-animation also counts as the user's.
- Check (interaction): "standby: the user's zoom stays, the map still recentres on the pin";
  the ◎ check now starts at zoom 12, so it fails if Overwatch off doesn't drop the user's zoom.
  pytest, `interaction` and `round` pass. The lock-on path with the user's zoom has no
  dedicated check.

## Animations (2026-12-07, released in v0.7.2)

- User asked for subtle animations "to feel more intentional, don't overdo it", e.g. the
  Settings tab switch. Plan approved; user chose an on/off switch in Settings (on by default).
- Motion only answers an action; nothing moves on its own, and poll updates never animate.
  One easing (`cubic-bezier(.2, .7, .2, 1)` / Qt `OutCubic`), 140 ms fades, 220 ms moves
  (`MOTION_MS` in `app.py`), 450 ms for the ring. Entrances move a little, exits only fade.
- **Settings tabs:** `_TabBar` (underline glides to the new tab) and `SettingsDialog._tab_in`
  (the new page slides 16 px in from its side and fades in through a `QGraphicsOpacityEffect`,
  which is removed afterwards; a quick second click finishes the last one first).
- **Page** (`web/style.css`, "motion" section, everything under `body.motion`): the details panel
  fades and slides in, and fades out. On a round screen the band rises from the bottom. Toast,
  notice, Overwatch status and legend fade (opacity only: round checks measure them at once).
  On select, a ring closes in on the aircraft (a square in radar). Uses `@starting-style` and
  `display … allow-discrete`, so the `hidden` logic is unchanged (Chromium 117+; Qt 6.7 has 118).
- **Switch:** `display/animations` → `display()["motion"]` → `setStyle()` toggles `body.motion`,
  also off when `prefers-reduced-motion` is set (QtWebEngine on Linux usually doesn't see the
  desktop setting). README mentions it, and tells Pi users to turn it off.
- Left out: `flyTo` on search (it fights the round-screen `panTo` and Overwatch's `setView`),
  marker motion between polls (dead reckoning), fading aircraft in/out, map ↔ radar
  crossfade, tooltip, menu and dialog effects.
- Checks: pytest 104 (display round-trip incl. `motion`). `interaction` +3 (select starts the
  ring and the panel transition; none with Animations off; tab switch animates and settles,
  also in `round`). The settings check now runs last in `interaction` (it waits ~1.2 s, which
  pushed the page-kill steps together). `interaction`, `round` and `radar` pass. Mid-animation
  frames looked at (tab glide, ring on map and radar); a stray line along the top of the tab
  bar was found that way and fixed (`setDrawBase(False)`). Not tried on Qt 6.7, the Pi,
  Windows, or in a real window.


- User asked for a more interesting README with a better intro and pictures. New top: icon,
  tagline, intro (what it's for, where the data comes from, the name), Highlights, a 2×2
  screenshot table, Quick start; the detailed list is now under "Features", unchanged.
- Screenshots in `docs/screenshots/` (map.jpg, radar.png, scope.png, overwatch.jpg, round.png;
  ~2.4 MB), made by the new `ui_checks.py readme DIR` mode from `--mock` data (no checks; picks a
  routed airliner on a wide mock orbit, cuts the round shot to a circle with transparent corners).
  Re-run it after visible UI changes. Photos stay off in the shots (the mock photo is a gradient).
- Pushed to main (730bc0a); GitHub rendering not checked by Claude.
- **Route bug found on the way, fixed after (user: "fix the route bug"):**
  `_lookup_route` read the callsign from `self.known`, which held only the latest poll. Clicking
  an aircraft the page still showed but the last fetch hadn't returned (e.g. after Overwatch
  moved the fetch area) showed the route as "unknown". Now `known` keeps each aircraft for
  `KNOWN_TTL_S` = 60 s after a fetch or search last returned it (`_remember()`, pruned on each
  successful fetch), the same as the page's `PRUNE_AFTER_MS`. New `interaction` check (43): a poll
  without the aircraft, then select it, route is "ok" (failed before the fix). pytest 104;
  `interaction`, `round`, `radar`, `security` pass. Also confirmed in the original Overwatch
  scenario. Not tried live.

## Settings window in tabs (2026-12-07, released in v0.7.1)

User: the Settings window was "very badly structured, hard to read" and the scrollbar covered
controls. The cause of the overlap: checkbox texts that don't wrap and long combo items made
the form wider than its scroll area, so the right edge (combo and spin arrows, "priority") ended
up under the scrollbar. User chose tabs over a regrouped single page or a sidebar.

- `SettingsDialog` (`squawk/app.py`): tabs **Display · Overwatch · API keys · Privacy**,
  each in its own scroll area with a 14 px gap to the scrollbar. Every control starts at the
  same left edge (label column + field column). Long explanations are dim notes
  (`QLabel[note="true"]`, MID grey) under their control. Checkbox texts are short ("Show",
  "Centred", "Load"). Track-first is a 2×2 grid. Inner circles are a grid with a Name /
  Diameter / Priority header, and the "Circle 2…5" labels are gone. Combos and spin boxes
  keep their own width.
- Attribute names unchanged, so `_open_settings` is untouched; a save round trip of every
  field was checked in a scratch script.
- Copy fixed: range rings centre on the nearest control centre, not the view centre. `<code>`
  removed from the keyring note: Qt's rich text swapped in a proportional bold font for it.
- Proxy error now shows above the buttons and switches to the Privacy tab.
- Spin boxes and combos are 24 px tall like line edits (were 32): `max-height: 18px` in `_qss`
  (QSS max-height is the content box). This also applies to the radar toolbar's interval box.
- Labels line up with their control's first line (see the CLAUDE.md pitfall).
- Keyboard focus: grey band on a focused checkbox or tab. The tab bar takes focus only via
  Tab; the dialog opens with focus on *Look*.
- README: settings paths name the tab (*Settings… → Privacy → Proxy* etc.).
- Checks: `ui_checks` `interaction` 42 (+3, at 720 px) and `round` 22 (+3, at 480 px): no tab
  wider than its scroll area and the tab bar fits; row labels within 1 px of their control;
  dialog shows the current settings. All pass on Python 3.14/Qt 6.12 and on Python 3.9/PySide6
  6.7.3 (the Pi's versions). `pytest` 104. User tried it on their laptop's touchscreen (2026-12-07):
  works. Not tried: the Pi's round screen, Windows outside CI.

## Review fixes (2026-12-07, released in v0.7.0)

From a whole-repo review (user: "do that" = apply all findings). Each bug was reproduced
first (offscreen script / screenshots), then fixed:
- **⌖ dropped a tapped aircraft**: `centered` was in `setOverwatch()`'s reset key, so toggling it
  cleared `ow.target`/`ow.manual`. Now Centred changes only the view; turning it off zooms back
  to the target (`map.setView(viewCentre(...), ow.zoom)`).
- **Round + Centred**: the watch circle's south part was under the details band. `fitPin()`
  (also used by ◎ now; `pinZoom` merged into it) puts the circle above the band when an aircraft
  is selected on a round screen (`viewCentre`, pad 0.4).
- **Round overlays**: the 2–3 line Overwatch status covered the error notice. `#notice` /
  `#toast` moved to `2vmin + 124 / 176 px`. A wrapping inner-circle list can still reach them.
- **Round menu**: the "Source" submenu had lost the 18 px mono font (`setFont()` doesn't reach
  pop-ups). `overlay_style()` sets the font as QSS now; combo box lists get it too.
- **History cache** pruned to the 5 min TTL on every store (it kept every trace forever).
- **Page process crash** (`renderProcessTerminated`, e.g. OOM on the Pi): the page is reloaded,
  at the current view. Before, the window stayed blank while polling went on.
- **Deselect with Overwatch on** (map tap, ×, Esc) re-picks at once; before, the status said
  "Following your pick …" until the next poll (minutes with quota pacing). Found because the
  `interaction` check for it only passed when a poll happened to land in time.
- Dead code removed: the view `bbox` (page → bridge → `coarse_query`, never used), OpenSky
  `clamp_bbox` (a no-op on coarse boxes: 0 changes in 200,000 random cases), `Settings.units` /
  `theme`, `Quota.updated` / `window_s`, duplicate `HEX_RE` in the bridge, radar `ac-tip` CSS
  (hidden anyway). `sendViewNoticeOnly()` merged into `zoomNotice()`. Round key figure "Alt"
  shows "—" like the others when unknown.
- Checks: pytest 104 (one `clamp_bbox` test removed). `interaction` 39 (+3: ⌖ keeps the tapped
  pick, ⌖ off zooms back, killed page process reloads with aircraft; Linux only, not tried on
  Windows), `round` 19 (+2: status/notice/toast don't overlap, Centred circle above the band;
  later steps moved 1.5 s), `radar` 20, `security` 13: all pass. Not tried live, on the Pi or
  on Windows.
- Seen, not changed then: spin boxes in the Settings window were taller (32 px) than line
  edits (24 px). Fixed later in the tabbed Settings window.

## UI polish (2026-12-07, released in v0.7.0)

- From a UI review (plan: user picked all four areas, then asked to include the Settings window):
  - **Tokens** ink/rule/text/accent/alert, map vs radar, in `TOKENS` (`squawk/app.py`), mirroring
    `web/style.css`. Keep both in sync.
  - **Overlays** (`#notice`, `#toast`, `#ow-status`): the panel's flat ink + 1 px rule + JetBrains
    Mono. Toast is neutral with an accent bar (it was red even for Overwatch info); red only for
    `#notice.error`. Overwatch status is three lines (bold state, distance · altitude, inner
    circles), built from text nodes.
  - **Settings window and ☰ menu**: `overlay_style()` + `_qss()`, dark in both looks, radar
    tokens in radar view. Colours must be QSS: with a stylesheet, Qt ignores parents' palettes.
    Spin/combo chevrons are `squawk/icons/{up,down}.svg` (QSS takes no data: URLs). JetBrains
    Mono WOFF2 loads via `QFontDatabase` here (FreeType with brotli); otherwise system monospace
    (untested on Windows). Dialog widened to 720 px (mono is wider, checkbox text can't wrap).
  - **Radar chrome**: toolbar and status bar dark in radar view (`chrome_qss`), clear checked
    state for Radar view / Overwatch in both looks.
  - **◎ / ⌖** are inline SVGs (dashed watch circle + pin; circle in a frame).
  - **Round**: `#p-now` key figures (Alt / Speed / Track / Squawk) under the header, round only;
    route city line hidden there.
- Follow-up (user feedback, same day): **controls are grayscale in both looks.** No pink accent
  in the UI (the Overwatch circle/pin and ow-in rings on the map keep theirs; errors stay red).
  Radar UI is neutral too: green only on the scope (targets, data blocks, rings, watch circle).
  Active states name both colours: toolbar checked = `#3a3d40` + white text + `#9aa1a8`
  border (was unreadable on a dark desktop theme: white text on the pink tint); ⌖ on = white
  on ink (map) / ink on white (radar). `TOKENS` is one tuple now; `dark_palette()` removed.
  Checked with a dark app palette offscreen (KDE-dark stand-in).
- Checks: interaction (toast not red, icons are SVG), round (key figures inside circle, values
  set), radar (chrome dark on, light again off). pytest 105; interaction/round/radar/outage pass.
  perf-radar unchanged (median 50 ms, p95 83 ms; its "no frame > 200 ms" check already failed
  before, max 216–333 ms offscreen).
- Not tried live, nor on Windows or the Pi.

## Overwatch "Centred" option (2026-12-07, released in v0.7.0)

- User asked for an Overwatch variant that tracks/selects as before but keeps the watch circle
  centred, without zooming to or following the aircraft. Setting `overwatch/centered`
  (default off), checkbox in Settings → Overwatch (greys out *Tracking zoom*). JS: `fitPin()`
  (the old standby framing) runs every step while centred; lock-on skips `setView`/`panTo`.
- Then the user asked for a button too: ⌖ (`centredControl`, same one-button Leaflet bar as ◎,
  now both made by `MapButton`), shown only while Overwatch is on (◎ only while off, so they
  share the spot); highlighted when active. Click → `Bridge.setOverwatchCentered(bool)` →
  `MainWindow._on_overwatch_centered` stores it and re-applies (no refetch: same area).
- ui_checks `interaction` +3 (⌖ shown while on and not under `#ow-status`; click → centred, target selected, pin centred,
  circle in view, setting stored; second click turns it off), `round` ⌖ inside the circle.
  pytest 105 (roundtrip test extended). The check's target sits near the pin, so it doesn't
  prove "not following" on its own. Not tried live.

## Centre-on-pin button (2026-12-05)

- User asked for a button to centre the screen on the pin. `PinControl` (Leaflet control,
  topleft under the zoom buttons, so it inherits radar/round styling and sits at the left
  middle on a round screen): ◎, shown only while a pin exists, `setView(pin, pinZoom())` =
  the same framing as standby. User decision: shown only while Overwatch is off (first
  greyed out while on, then the user asked to hide it completely). (`#ow-status` now sits at left 54 px, beside the ⌖ button that shows while Overwatch
  is on (2026-12-07).)
- ui_checks: `interaction` +2 (hidden while on; centres with the circle in view when off),
  `round` +2 (hidden without pin and with Overwatch on; inside the circle when off). pytest 105, both modes pass on Qt 6.12 and 6.7.

## Icon direction + Overwatch manual pick (2026-12-05, commit 52a053c)

- User report from the Pi: some icons pointed north while flying south-east. Cause: no track
  in the data → `track_deg ?? 0`. Fix: adsbx parser also falls back to readsb's `calc_track`;
  the page keeps `e.course` = track, else the bearing of the last move (> 0.05 nm), else the
  last course. Not confirmed which field the real aircraft lacked (no live probe, quota).
- User report: tapping plane B while Overwatch tracked A kept following A. Now a manual select
  sets `ow.manual`, which wins over every tier (inside the circle or not) until it goes stale
  (it leaves the blurred fetch area → stale after 30 s); status says "following your pick".
  A non-silent deselect (map tap, ×, Esc) clears `ow.manual` and `ow.target`, so Overwatch
  picks and selects again (before, deselecting the auto target left it followed but unselected).
- pytest 105 (calc_track test), ui_checks `interaction` +3 checks, `round` pass, on Qt 6.12 and 6.7.

## Round screen + standby centring (2026-12-05, commit d29ad28)

- For the user's gift: Pi 3B+ kiosk (64-bit Raspberry Pi OS Lite, Xorg + matchbox-window-manager,
  `xrandr -s 1280x720`, `--disable-gpu`) with a round 720×720 **touch** screen.
- `display/round` (Settings → Display): toolbar + status bar hidden (`_apply_display`), page
  `body.round` CSS keeps everything inside the inscribed circle (vmin units): ☰ button top
  centre → `Bridge.showMenu` → `MainWindow._show_menu` (QMenu: Source, Radar view, Overwatch,
  Settings…, Leave round screen mode; touch-sized items). Zoom buttons at the left middle,
  map credit bottom centre (dark), details as a solid band over the bottom third (`#band`, edge
  to edge, cut by the bezel; user asked for this look) with the text in a centred 58vmin column
  (`#panel`, scrolls); `viewCentre()` puts the selected/tracked aircraft at 32 % height, tooltip
  above the band, altitude legend hidden. The Settings dialog
  opens at 1/1.5 of the window and centred (scrolls; long lines are clipped on the right).
  Radar/Overwatch actions are also added to the window so their shortcuts work without toolbar.
- Overwatch standby now re-centres and refits the watch circle on every step (and on map
  resize), not just when entering standby. Applies on all screens.
- Fixes found on the way: `#tip` hidden on deselect (touch never sends mouseleave); panel
  scrolls to the top on a new selection.
- Verified: pytest 104/104 and ui_checks `interaction` + new `round` mode (14 checks: every
  overlay's box inside the circle, menu, tooltip, panel scroll, tracking above the panel,
  standby re-centre after a drag, black radar, leaving the mode) on Qt 6.12 and on
  Python 3.9 + PySide6 6.7.3. Not tried on real hardware or with real touch input; long-press
  for the Overwatch pin on touch is untested (Chromium normally sends `contextmenu`).

## Raspberry Pi / bullseye (2026-12-05, commit 27b1efe)

Bullseye has Python 3.9 and glibc 2.31. The newest PySide6 aarch64 wheel for glibc 2.31 is
6.7.3 (6.8+ need manylinux_2_39), and it does include QtWebEngine. Changes: minimum Python
lowered to 3.9 (pyproject, both installers, README; the code already ran on it), and
`app.py` uses `hasattr` fallbacks for two Qt 6.8-only APIs (`permissionRequested` → deny via
`featurePermissionRequested`; `setPersistentPermissionsPolicy` skipped, since Qt < 6.8 never
stores permissions). Verified in a uv venv (Python 3.9 + PySide6 6.7.3, x86_64): pytest 104/104,
ui_checks `interaction` + `security` pass. On the real Pi 3B+ the shipped OS was 32-bit
(armv7l: no PySide6 wheels), so the user reflashed 64-bit Lite; Squawk runs there (1–2 fps at
1080p, usable at 720p). Since 2026-12-16 CI has a
job on Python 3.9 + PySide6 6.7.3 (review fixes).

## Overwatch (2026-12-04, merged from `feature/overwatch`, released in v0.6.0)

- User asked for a pin + radius mode: standby view when empty, lock on to the closest
  aircraft, keep it centred, show details. User picked the name "Overwatch".
- Right-click places the pin, `Ctrl+O` toggles, Settings: radius 1–250 nm (25), tracking
  zoom 8–15 (11), "Clear the pin". Target is sticky while inside the circle.
- History for Overwatch picks is a setting (`overwatch/history`, default off): each lock-on
  would cost 2 adsb.lol requests, ~300–600/day in medium traffic. Manual clicks and cached
  history (5 min) still load as before. Bridge: `selected(hex, by_overwatch)`, new slot
  `overwatchSelect`.
- Left out on purpose: several pins, sound/desktop alerts, filters (altitude/type/airborne),
  auto-off when dragging the map (the mode recentres on every update).
- `pytest` 101 passed (new `tests/test_overwatch.py`); `ui_checks interaction` all pass incl.
  the 4 new Overwatch checks (lock-on, centred after polls, standby, off). Not tried live yet.
- Seen in the screenshots: the squawk hover tooltip (`#tip`) from the earlier hover check stays
  visible after deselect when no mouseout happens. Only in the test; worth a look.

## Overwatch circles + triggers (2026-12-04, released in v0.6.1)

- User asked for several circles (limit 3–5, picked 5 = watch + 4 inner) and triggers.
  Decisions: triggers apply to the watch circle only; inner circles can take priority;
  in-app toast on a trigger lock-on; inner circles list aircraft in `#ow-status` + `.ow-in`
  ring. Diameter in km (user thinks "1 km overhead circle"), watch radius stays nm.
- Settings `overwatch/circles` (JSON, validated: ≤ 4, name ≤ 20 printable, 0.1–100 km,
  malformed → default Overhead circle) and `overwatch/triggers` (military, fastjet = cat A6,
  supersonic = Mach ≥ 1, emergency). Target tiers in `owTier()` (`web/app.js`).
- Left out: per-circle trigger matrix, desktop notifications/sound, type lists for fighters.
- `pytest` 104 passed; `ui_checks interaction` all pass incl. 4 new checks (trigger beats
  closer civil, Overhead list + ring, priority beats trigger, rings cleared when off).
  Not tried live; real A6 / Mach ≥ 1 traffic is rare, so those triggers are unproven on data.
- Settings dialog now scrolls (`QScrollArea`, buttons outside it): it had grown taller than
  small screens and Qt squeezed the wrapped notes. README Overwatch section rewritten as steps.

## Verified (2026-12-04, squawk meanings per region, released in v0.6.0)

- Hovering the squawk shows what the code means where the aircraft is: UK codes from NATS
  (effective 2026-10-29), Europe-wide allocations from EUROCONTROL CAL v4.13 (2026-03-04: which
  country/centre assigns it, or which keeps it), US from FAA JO 7110.66H, Germany's TMZ listening
  squawks from AIP VFR ENR 1-19 (19 MAR 2026). Region = ICAO prefix of the nearest ACC within
  400 nm (`acc.js` 4th field). Known limit: near borders it can pick the neighbour (Helsinki →
  Tallinn). Canada and the rest of the world: only the generic text.
- User decided (2026-12-04) to bundle the data condensed/reworded; EUROCONTROL publishes no
  reuse terms for the CAL, NATS allows "materially transformed" use. Sources aren't committed.
- The NATS zip's `.sha256` did not match its `.xlsx` (2026-10-29 edition); content looked sane.
- Germany publishes no full code list; only 7000 and the TMZ listening squawks are in the AIP.
- `pytest` 97 passed (new `tests/test_squawk_codes.py`, invented rows); `ui_checks interaction`
  all pass incl. "squawk meaning depends on region".
- Next CAL/NATS editions: re-run `tools/make_squawk.py` (NATS next edition 2026-12-24).

## Verified (2026-12-04, field explanations, v0.5.0)

- Hovering a details row or badge shows a plain-English explanation: squawk (7500/7600/7700,
  region-labelled 7000/1200/2000/1000/7400/7004, otherwise "assigned by ATC"), position source
  per value, category, ICAO hex, callsign, altitudes, speeds, track, wind/temperature.
  Texts live in `SQUAWK_HELP`, `POS_HELP`, `HELP` in `web/app.js`.
- It's one persistent `#tip` div plus a delegated listener, not `title=""`: `tick()` rebuilds the
  table every second, and that would close native tooltips.
- `pytest` 92 passed; `ui_checks interaction` all pass, including the new "squawk hover
  explanation shown" check (screenshot `1c-tip.png`).

## Verified (2026-12-02)

- `pytest`: 21 passed (parsers against recorded live data and edge cases, backoff, quota,
  rate limiter, mock, history parsers, offscreen smoke test).
- `tools/ui_checks.py`, all run offscreen:
  - interaction: click, panel, history, trail growth, Esc, search, toast, zoom notice.
  - outage: error shown, data kept, all aircraft grey after 30 s, nothing pruned, recovered at
    about 81 s.
  - perf: 2,007 aircraft, slowest frame while panning 150 ms (limit 200 ms), median 67 ms in
    **software rendering**; full update 40 ms.
  - live: adsb.fi 159–211 aircraft over Frankfurt within 10 s; OpenSky 114–167; adsb.lol works
    when its quota allows; history from adsb.lol (2 h 9 min, 659 points) and OpenSky
    (25 min, 52 points).
- `install.sh`: install, launch from the launcher, and uninstall tested in a throwaway HOME;
  `desktop-file-validate` passes.
- Rename to Squawk: settings migration tested; all checks above re-run after the rename.

## Verified (2026-12-03, fifth session: more aircraft details, altitude-coloured trail)

Released in v0.4.0.
- Parser: new optional model keys (`base.EXTRA_KEYS`): `alt_geom_ft`, `sel_alt_ft` (MCP, else
  FMS), `ias_kt`, `tas_kt`, `mach`, `wind_dir`, `wind_kt`, `oat_c`, `pos_source` (readsb
  `type` → ADS-B/ADS-R/TIS-B/MLAT/…), `year`. Range-checked; out-of-range → None. OpenSky
  fills `alt_geom_ft` and `pos_source` (index 16); all others None. Every source returns the
  same key set (`no_extras()`).
- Panel: sections Aircraft / Flight / Now / Position (`tr.sec` rows; `ui_checks` reads
  `#p-fields tr:not(.sec)`), header shows `desc` (e.g. "BOEING 787-9 Dreamliner") when known.
- Trail: map look colours it by altitude (`altColor`, 1,000 ft bands, one polyline per band
  over a dark casing), legend bottom left while selected; radar look keeps one green line.
  Trail points are `[lat, lon, alt, on_ground]`. `_debug().trailCount` replaces `trailLine`.
- Mock history now climbs from the ground in its first 15 min, so colours show offline.
- `pytest` 73 passed; `ui_checks` interaction (new: ≥ 4 trail colours + legend, sections,
  legend/trail gone after deselect), radar, security pass; perf passes in 2 of 3 runs
  (one 266 ms frame, the known software-rendering noise; perf doesn't select an aircraft).
- **Aircraft photos** (built after the user asked, same session): `squawk/sources/photos.py`,
  setting `privacy/photos` = off (default) | airport-data | planespotters, chosen by the user
  ("both, user picks in Settings"). Findings 2026-12-03:
  - Planespotters `GET https://api.planespotters.net/pub/photos/hex/{hex}` answers **403**
    "Server User-Agent strings must include a contact URL or email" to `Squawk/0.3.1`; with
    `Squawk/0.3.1 (+https://github.com/NyxeI/squawk)` it answers 200. Images on
    `t.plnspttrs.net` (`thumbnail_large` 420×280). Its API docs page blocks automated fetches,
    so its written terms were **not read**; we follow credit + link back.
  - airport-data.com `GET /api/ac_thumb.json?m=HEX&n=1` works with the plain UA:
    `{"data": [{image, link, photographer}]}`, thumbnails only 200×112. Reuse terms unclear.
  - adsbdb `/v0/aircraft/{hex}` also has airport-data photo URLs, but no photographer: unused.
  - Thumbnail downloaded in Python (≤ 1 MB, JPEG/PNG by magic bytes, https on the provider's
    host only, no redirects), sent as `data:` URL; CSP unchanged. In-memory cache (6 h, 40).
  - `pytest` 90 passed (`tests/test_photos.py`); `ui_checks interaction` (mock photo shown with
    credit, removed on deselect) and `security` (off by default; `javascript:` link refused;
    hostile credit shown as text) pass; one live lookup per provider worked.
  - Not tried in the real app window with a live source (only the fetch path and the mock UI).

## Verified (2026-12-03, route feature)

- `pytest`: 26 passed (new: callsign filter, adsbdb parser, plausibility incl. multi-leg,
  404 → unknown, mock routes).
- `tools/ui_checks.py interaction`: all pass, incl. route header/rows/map line on select and
  line removed on deselect; no JS errors.
- Live: adsb.fi + adsbdb, 3 airliners near FRA (AFR95LE CDG→CPH, CPA291 HKG→BRU,
  BAW911U FRA→LHR), all plausible.

## Verified (2026-12-03, radar view)

- `pytest`: 57 passed (3 new in `tests/test_display.py`).
- `ui_checks radar` (new): toolbar toggle switches and saves; all markers become radar
  targets; leader = 1 min of flight and doubles per zoom step; data block text; selection,
  panel, trail still work; data blocks hidden at zoom ≤ 7 except the selected one; black
  scope removes the tile layer (0 tiles in the page), loads and credits the coastlines;
  back to map restores silhouettes and tiles; no JS errors. `interaction`, `security`
  (+ hostile callsign in the data block stays text) and `perf` (map: max 150 ms) pass.
- `perf-radar`, 2,000 aircraft, software rendering: median pan frame 50 ms (map look:
  67 ms), p95 83–117 ms, scope canvas draw 5–9 ms. **But single frames of 170–316 ms** in most
  runs, usually just after the first poll update during the pan; it moves around and does
  not repeat on the second update (GC or compositor, not pinned down). So `perf-radar`
  usually reports one FAIL on the 200 ms rule. Not measured on a real GPU.
- Fixed on the way: 2,000 `will-change: transform` layers (median 117 → 50 ms) and
  redrawing the canvas on every `move` frame.
- User liked it, then asked for rings on **real controller positions** (chose area control
  centres over airports) and a less "AI-looking" panel (white text, JetBrains Mono).
  `web/data/acc.js`: 80 ACCs/ARTCCs in Europe + North America, written from memory at
  town-level accuracy, **not checked against an official source**. Rings are true distance
  circles around the nearest centre within 800 nm of the view centre; bearing labels sit
  where each 30° line leaves the view. `ui_checks radar` covers Langen near FRA, Zurich
  when panned there, and none over central Asia; panel text white + font loaded.
- CSP: `font-src 'none'` → `'self'` for the bundled font; `.woff2` added to the scheme
  handler's MIME whitelist.

## Verified (2026-12-03, privacy & hardening, v0.2.0)

- `pytest`: 54 passed (28 new in `tests/test_security.py`). After review, two fixes: a
  secret stored in the keyring is no longer dropped when Settings is saved during a run
  without keyring; OpenSky boxes that cross the date line (e.g. Fiji) no longer get cut at
  ±180°.
- `ui_checks`: interaction, outage, perf (max frame 133 ms, median 67 ms: no regression) and
  the new **security** mode all pass. Security mode: page served from `squawk://app/`, file
  reads blocked, eval and inline handlers blocked by CSP, no cookies or local storage,
  hostile API text rendered as text (also in route fields and map tooltips), navigation
  blocked.
- Proxy, against a local fake proxy that logs and refuses: API calls (`CONNECT
  opendata.adsb.fi:443`) and all tiles (24× `CONNECT tile.openstreetmap.org:443`) went to the
  proxy and nothing loaded. A SOCKS proxy without PySocks keeps the app offline with a clear
  error. **Not tested through a real Tor or SSH proxy** (none running).
- Live: adsb.fi saw `lat/50.0000/lon/8.5000/dist/25` for a view zoomed in on Frankfurt
  centre, and the User-Agent `Squawk/0.1.0`.
- `install.sh` in a throwaway HOME: system PySide6/requests reused; PySocks 1.7.1 and keyring
  installed as wheels into the venv; `--uninstall` works.
- Keyring: covered with a fake backend only. **Not tried against the real KWallet** here:
  `python-keyring` is not installed system-wide, so `python -m squawk` from the source tree
  keeps secrets in the INI. The `install.sh` venv has keyring and migrates on first start.

## GitHub repository settings (2026-12-03)

- Private vulnerability reporting: on (SECURITY.md points there).
- Secret scanning and push protection: on.
- Ruleset "Protect main" (id 28641281): `main` can't be force-pushed or deleted; normal
  pushes work. Branch `hardening` was merged and deleted (never pushed).

## Data source findings (December 2026)

- **Routes, adsb.lol `/api/0/routeset`:** request body matches the OpenAPI schema
  (`{"planes":[{callsign,lat,lng}]}`), but on 2026-12-03 it answered **HTTP 201 with an empty
  body** for stale and live callsigns. Not used.
- **Routes, adsbdb.com `GET /v0/callsign/{CS}`:** no key, no documented rate limit, no
  rate-limit headers. Unknown callsign → 404 `{"response":"unknown callsign"}`. Some routes
  have a `midpoint`. The route data (David Taylor / Jim Mason) **may not be copied, published or
  put into other databases** without permission: Squawk shows live lookups only, caches in
  memory, and the test fixtures are invented. `/v0/aircraft/{hex}?callsign=` exists too
  (aircraft + route in one call) but isn't used.

- **adsb.lol:** 500 requests/day per IP without a key. The daily window is a fixed 24 h bucket,
  and bursts are allowed within it. Headers: `x-ratelimit-limit: 500, 500;w=86400`,
  `x-ratelimit-remaining`, `x-ratelimit-reset` (seconds). Over the limit it returns 429 with
  `Retry-After`. Keys go in `x-api-key`: anonymous 500/day, adhoc 1,000/day, feeder 7,200/day.
  OpenAPI at `https://api.adsb.lol/api/openapi.json`.
  - Free (unmetered) paths: `/api/0/routeset` (Phase 2 routes) and `/0/*`.
  - History: `/1/trace/full/{hex}` returns about 25 h of readsb trace (gzip). Rows are
    `[secs_after_timestamp, lat, lon, alt|"ground", gs, track, flags, vrate, …]`; flags bit 1 =
    stale, bit 2 = new leg. Squawk keeps only the last leg.
  - `/1/trace/full` is rewritten only every ~15 min (last point 912 s old on 2026-12-03), so
    the history ended well before the session trail and a straight line joined them.
    `/1/trace/recent/{hex}` (same format, last ~18 min, newest point seconds old) is now
    fetched too and appended after the last full row: **2 metered requests per selection**.
  - **One of its servers, 185.233.105.52, accepts connections and never answers.** That shows
    up as occasional 10 s timeouts followed by a retry.
- **adsb.fi:** responds with the legacy `aircraft` key (not `ac`), sends no rate-limit headers,
  documented limit 1 request/s. Registration lookup is `/v2/registration/{reg}`.
- **airplanes.live:** answers HTTP 403 and asks projects to email contact@airplanes.live first.
  The source stays in the list; the app shows the error and backs off.
- **OpenSky:** `extended=1` rows have 18 fields (category at index 17). Remaining credits come in
  `X-Rate-Limit-Remaining` (no reset time, so there's no pacing). History is
  `/tracks/all?icao24=&time=0`, with path rows `[time, lat, lon, baro_alt_m, track, on_ground]`.
  It has no callsign or registration search; Squawk searches the last area result instead.
- **OSM tiles** are requested with Squawk's User-Agent, as the tile usage policy requires.

## Where the implementation differs from SPEC.md

- The project name is Squawk; paths are `squawk/` and `~/.config/Squawk/Squawk.ini`.
- The default source is **adsb.fi**, not adsb.lol, because of the adsb.lol daily quota.
- Rate-limit pacing and an optional adsb.lol key were added. The spec's acceptance criterion
  "never exceed a source's rate limit" now needs them.
- Flight history since takeoff is loaded from the APIs; the spec only asked for a session trail.
- Units and theme settings don't exist yet (unused placeholders removed 2026-12-07). Their toggles are Phase 2.
- `tools/ui_checks.py`, `--mock-count`, `--mock-outage` and `--smoke-test` are additions for testing.
- Icons shrink at zoom ≤ 7 so dense traffic stays readable.

## Open items

**Need the user:**
- Optional: `sudo pacman -S python-pysocks python-keyring` for SOCKS and keyring support
  when running from the source tree.
1. Optional: get an adsb.lol API key (adhoc form or feeder), or email airplanes.live.
2. Optional cleanup: delete the old folders `~/.config/SkyTrack`, `~/.cache/SkyTrack` and
   `~/.local/share/SkyTrack`. Settings are copied to the new location on first start.
3. Restart the app. A window running pre-fix code (adsb.lol every 5 s) was still open at the
   end of the session and used up the shared adsb.lol quota.

**Not verified yet:**
- Windows on a real PC: CI on `windows-latest` covers tests, UI checks and the install.ps1
  round trip (first run 2026-12-03 found the case-insensitive path issue fixed in v0.3.1).
  Still open: a manual test on a real PC (Start menu, taskbar icon, tiles,
  settings in `%APPDATA%\Squawk`, keyring → Credential Manager, `-Uninstall`).
- Real-GPU performance with 2,000 aircraft (only software rendering was measured), and real
  mouse use beyond the user's quick look.
- OAuth2 login for OpenSky with real client credentials (no account was available).

**Known limitations:**
- Zoomed-out world sample (2026-12-09, user picked OpenSky over adsb.fi's feeder-only
  `/v2/snapshot` and over tiling 250 nm circles): anonymous OpenSky allows about 100 snapshots
  (~100 min zoomed out) per day, and the world source's credits aren't shown in the status
  bar. OpenSky has little mid-ocean coverage. Positions jump once a minute (no dead reckoning)
  and are greyed only after 150 s. Not tried live yet.
- Map tiles still show which area you view (in tile resolution); only a proxy or VPN hides
  your IP from the tile servers. Flight history and route lookups name the selected aircraft.
- OpenSky area queries now use the blurred circle's square as bbox, which is larger than the
  view. Small views stay at 1 credit (≤ 25 sq°); large views can land one credit tier higher
  (25–100 → 2, 100–400 → 3 credits per request).
- Near the date line (blurred circle crosses ±180°) OpenSky gets a box spanning all
  longitudes in that latitude band: more aircraft returned and 4 credits per request.
- Routes are the *usual* route per callsign and can be wrong; the plausibility check (within
  max(150 nm, 20 % of route length) of the great circle) only catches gross mismatches.
  Plausibility is computed once at selection, not re-checked while the panel stays open.
- While the adsb.lol quota is used up, history is unavailable for the adsb.fi and
  airplanes.live sources too, because their history comes from adsb.lol.
- History on anonymous OpenSky can take up to 10 s (one request per 10 s).
- adsb.lol history takes two requests (full + recent), about 1 s more per selection. When
  its unresponsive server is hit, "loading…" can last ~20 s (timeout + retry, twice).
- Gaps in the trail are not marked (a straight line joins them); real coverage gaps (no
  receivers, no satellite data as on FR24) still look like that. The drawn trail is smoothed
  (2 Chaikin passes, segments over 5 km left straight); the stored points stay raw. The history polyline is
  thinned to at most 4,000 points. A missing altitude in a history trace is drawn as
  "ground" (readsb uses it for ground; OpenSky for unknown).

## Suggested next steps

0. Radar view: user feedback on the look; optional ideas: leader length setting (1/2/3 min),
   altitude-coloured targets, data block with aircraft type.

The data-accuracy items were discussed with the user and offered, but not yet chosen.
1. Smooth movement between polls (dead reckoning). This removes the 5 s jumps; it is a Phase 2 item.
2. Honest altitude display: label it as barometric ("FL350" or "baro") and show GPS altitude
   (`alt_geom`) alongside.
3. Position accuracy (`nac_p`) in the details panel (position source is done).
4. Remaining Phase 2 from `SPEC.md` §1 (route and photo are done): Follow mode, filters, unit toggle,
   dark theme.
5. Later: Flatpak or AppImage.
