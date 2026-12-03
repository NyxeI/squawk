# Squawk — project status

Last updated: **2026-12-03**, second session. Version 0.1.0, branch `main`, public remote
https://github.com/NyxeI/squawk (pushed 2026-12-03 at `ccb53ae`; the route feature below is
not committed or pushed yet unless git says otherwise).

## Where things stand

The MVP from `SPEC.md` (milestones 1–8) is built, verified and committed. Phase 2 has not been
started. The user has run the app and said it "looks good already".

| Area | State |
|---|---|
| Map, rotated icons by category, continuous altitude colors, emergency pulse | done |
| Sources: adsb.fi (default), adsb.lol, airplanes.live, OpenSky (anonymous + OAuth2), mock | done |
| Poller: interval, view-based queries, 0.5 s debounce, 250 nm cap + notice | done |
| Details panel (dual units), selection, Esc / empty-click deselect, hover tooltip | done |
| Trail during the session + **flight history since takeoff**, loaded on select | done (beyond spec) |
| Search (hex / callsign / registration), "Not currently tracked" | done |
| Errors: backoff ×2 up to 60 s (Retry-After honored), stale greying after 30 s, auto-recovery | done |
| **Quota pacing** from rate-limit headers; quota shown in status bar | done (beyond spec) |
| Settings: source, interval per source, last view, window geometry, adsb.lol key, OpenSky client | done |
| install.sh (venv, launcher, .desktop, icon, `--uninstall`), README, GPL-3.0 license | done |
| **Flight route** (origin → destination, airline, remaining distance, map line, plausibility) | done 2026-12-03 |
| Security: navigation locked to local page; settings file 0600, folder 0700 | done |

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

## Verified (2026-12-03, route feature)

- `pytest`: 26 passed (new: callsign filter, adsbdb parser, plausibility incl. multi-leg,
  404 → unknown, mock routes).
- `tools/ui_checks.py interaction`: all pass, incl. route header/rows/map line on select and
  line removed on deselect; no JS errors.
- Live: adsb.fi + adsbdb, 3 airliners near FRA (AFR95LE CDG→CPH, CPA291 HKG→BRU,
  BAW911U FRA→LHR), all plausible.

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
- Units and theme settings are stored with defaults only. Their toggles are Phase 2.
- `tools/ui_checks.py`, `--mock-count`, `--mock-outage` and `--smoke-test` are additions for testing.
- Icons shrink at zoom ≤ 7 so dense traffic stays readable.

## Open items

**Need the user:**
1. Review, commit and push the route feature. (Done already: the remote exists and `REPO_URL`
   points at the GitHub repo.) Commits stay `Nyxel <>` (empty email), so GitHub doesn't link them.
2. Optional: get an adsb.lol API key (adhoc form or feeder), or email airplanes.live.
3. Optional cleanup: delete the old folders `~/.config/SkyTrack`, `~/.cache/SkyTrack` and
   `~/.local/share/SkyTrack`. Settings are copied to the new location on first start.
4. Restart the app. A window running pre-fix code (adsb.lol every 5 s) was still open at the
   end of the session and used up the shared adsb.lol quota.

**Not verified yet:**
- Real-GPU performance with 2,000 aircraft (only software rendering was measured), and real
  mouse use beyond the user's quick look.
- OAuth2 login for OpenSky with real client credentials (no account was available).

**Known limitations:**
- Routes are the *usual* route per callsign and can be wrong; the plausibility check (within
  max(150 nm, 20 % of route length) of the great circle) only catches gross mismatches.
  Plausibility is computed once at selection, not re-checked while the panel stays open.
- While the adsb.lol quota is used up, history is unavailable for the adsb.fi and
  airplanes.live sources too, because their history comes from adsb.lol.
- History on anonymous OpenSky can take up to 10 s (one request per 10 s).
- The trail is a single color and gaps are not marked. The history polyline is thinned to at
  most 4,000 points.

## Suggested next steps

The data-accuracy items were discussed with the user and offered, but not yet chosen.
1. Smooth movement between polls (dead reckoning). This removes the 5 s jumps; it is a Phase 2 item.
2. Honest altitude display: label it as barometric ("FL350" or "baro") and show GPS altitude
   (`alt_geom`) alongside.
3. Position source (ADS-B / MLAT / TIS-B) and accuracy (`nac_p`) in the details panel. The data
   is in the API responses but currently dropped by the parser.
4. Remaining Phase 2 from `SPEC.md` §1 (the route is done, via adsbdb): photo with credit (Planespotters), Follow mode, filters, unit toggle,
   dark theme.
5. Later: Flatpak or AppImage.
