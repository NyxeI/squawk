// SPDX-License-Identifier: GPL-3.0-only
// Squawk map front-end. Python calls App.* via runJavaScript; JS calls Python via the
// QWebChannel object `bridge`.
"use strict";

const App = (() => {
  const MAX_RADIUS_NM = 250;
  const PRUNE_AFTER_MS = 60_000;  // relative to the last successful update; = KNOWN_TTL_S in app.py
  const STALE_AFTER_MS = 30_000;  // wall clock: grey out
  const WIDE_STALE_MS = 150_000;  // zoomed out: a snapshot every WORLD_INTERVAL_S (60 s, app.py) + position age
  const TRAIL_MAX = 500;
  const NM = 1852;

  const LEAD_MIN = 1;       // radar leader line: distance flown in this many minutes
  const LEAD_MAX_PX = 260;
  const DOTS = 5;           // radar history dots per aircraft

  let map = null, bridge = null, layer = null, trailLayer = null, routeLayer = null, tiles = null;
  let tilesFailed = false;
  let owLayer = null;
  let trailCount = 0;  // points in the drawn trail, for tests
  let selected = null, lastSuccess = 0, debounce = null;
  let wide = false;  // showing a thinned world snapshot (zoomed out past MAX_RADIUS_NM)
  const staleMs = () => wide ? WIDE_STALE_MS : STALE_AFTER_MS;
  let disp = {style: "map", background: "dark", rings: true};  // look, set by Python
  // hex -> {d, marker, rot, el, shape, color, trail, lastSeen}; trail points are
  // [lat, lon, alt_ft|null, on_ground], like the history points
  const store = new Map();
  const isRadar = () => disp.style === "radar";
  const isBar = () => document.body.classList.contains("bar");  // details as a bottom bar (setStyle)

  // ------------------------------------------------------------ helpers
  const $ = (id) => document.getElementById(id);
  const fmt = (n, d = 0) => n.toLocaleString("en-US", {maximumFractionDigits: d, minimumFractionDigits: d});
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  function shapeFor(d) {
    if (isRadar()) return "radar";
    const c = d.category || "";
    if (c === "C1" || c === "C2") return "ground";
    if (c === "A7") return "heli";
    if (c === "A5" || c === "A4") return "heavy";
    if (c === "A1" || c === "A2" || c === "B1" || c === "B4") return "light";
    return "jet";
  }
  const SIZES = {heavy: 30, jet: 24, light: 21, heli: 24, ground: 12, radar: 14};

  // Continuous altitude scale: orange (0 ft) -> yellow -> green -> blue -> purple (40k+)
  const STOPS = [[0, [255, 130, 0]], [4000, [230, 200, 0]], [10000, [40, 180, 70]],
                 [25000, [30, 130, 230]], [40000, [150, 60, 220]]];
  const colorCache = new Map();
  function altColor(d) {
    if (d.on_ground) return "#8a8f94";
    if (d.alt_ft == null) return "#b0b5ba";
    const a = Math.max(0, Math.min(40000, Math.round(d.alt_ft / 250) * 250));
    let c = colorCache.get(a);
    if (c) return c;
    let i = 1;
    while (i < STOPS.length - 1 && a > STOPS[i][0]) i++;
    const [a0, c0] = STOPS[i - 1], [a1, c1] = STOPS[i];
    const t = Math.max(0, Math.min(1, (a - a0) / (a1 - a0)));
    c = `rgb(${c0.map((v, k) => Math.round(v + (c1[k] - v) * t)).join(",")})`;
    colorCache.set(a, c);
    return c;
  }

  const label = (d) => d.callsign || d.reg || d.hex.toUpperCase();

  // ------------------------------------------------------------ init / view
  function init(cfg) {
    map = L.map("map", {zoomControl: true, worldCopyJump: true, minZoom: 2, maxZoom: 18,
                        preferCanvas: true})
      .setView(cfg.center, cfg.zoom);
    tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    });
    tiles.on("tileerror", () => { tilesFailed = true; });
    Object.assign(disp, cfg.display || {});
    if (!blackScope()) tiles.addTo(map);
    map.attributionControl.setPrefix(`Squawk ${esc(cfg.version)} · Leaflet`);
    layer = L.layerGroup().addTo(map);
    trailLayer = L.layerGroup().addTo(map);
    routeLayer = L.layerGroup().addTo(map);
    owLayer = L.layerGroup().addTo(map);
    const svg = (body) => `<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6"
                                aria-hidden="true">${body}</svg>`;
    pinControl = new MapButton({cls: "pin-control", title: "Centre on the Overwatch pin",
      // the watch circle (dashed, as on the map) around the pin
      icon: svg('<circle cx="10" cy="10" r="7" stroke-dasharray="3 2.2"/><circle cx="10" cy="10" r="2.4" fill="currentColor" stroke="none"/>'),
      click: () => { if (ow.pin && !ow.on) fitPin(); }}).addTo(map);
    centredControl = new MapButton({cls: "pin-control-on centred-control",
      // the watch circle held in a frame
      icon: svg('<path d="M2 6V2h4M14 2h4v4M18 14v4h-4M6 18H2v-4"/><circle cx="10" cy="10" r="3.4" stroke-dasharray="2.4 1.6"/>'),
      title: "Overwatch: keep the watch circle centred (don't zoom to or follow the aircraft)",
      click: () => {  // Python stores it and sends it back via setOverwatch
        if (bridge) bridge.setOverwatchCentered(!ow.centered); else setOverwatch({centered: !ow.centered});
      }}).addTo(map);
    map.on("contextmenu", (ev) => {  // Python validates, stores and sends it back via setOverwatch
      if (bridge) bridge.placeOverwatch(JSON.stringify({lat: ev.latlng.lat, lng: ev.latlng.lng}));
    });

    map.on("moveend", () => { clearTimeout(debounce); debounce = setTimeout(sendView, 500); });
    const zoomClass = () => {
      const z = map.getZoom(), c = map.getContainer().classList;
      c.toggle("z-far", z <= 6);
      c.toggle("z-mid", z === 7);
    };
    map.on("zoomend", zoomClass);
    map.on("zoomstart", () => { zooming = true; });
    map.on("zoomend", () => { zooming = false; });
    // shortcut: a zoom Leaflet drops mid-animation also counts as the user's; harmless, ⌖ resets it
    map.on("zoomend", () => { if (ow.on && map.getZoom() !== owZoom) ow.userZoom = true; });
    zoomClass();
    Scope.init();
    map.on("zoomend", () => { if (isRadar()) for (const e of store.values()) render(e); });
    map.on("click", () => deselect());
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeDetails(); });
    $("panel-close").addEventListener("click", () => closeDetails());
    $("round-menu").addEventListener("click", () => { if (bridge) bridge.showMenu(); });
    map.on("resize", () => { if (ow.standby || ow.centered) overwatchStep(); });  // e.g. toolbar hidden: refit
    initTips();
    $("panel-toggle").addEventListener("click", () => {
      const p = $("panel");
      p.classList.toggle("collapsed");
      $("panel-toggle").textContent = p.classList.contains("collapsed") ? "‹" : "›";
    });
    setInterval(tick, 1000);
    setStyle({});
    sendView();
  }

  const viewRadiusNm = () => { const b = map.getBounds(); return map.distance(b.getSouthWest(), b.getNorthEast()) / 2 / NM; };

  function sendView() {
    const c = map.getCenter(), b = map.getBounds();
    const lon = ((c.lng + 540) % 360) - 180;  // wrap after worldCopyJump
    const v = {lat: c.lat, lon, zoom: map.getZoom(), radius_nm: Math.min(viewRadiusNm(), MAX_RADIUS_NM),
               capped: zoomNotice(), bounds: [b.getSouth(), b.getWest(), b.getNorth(), b.getEast()]};
    if (bridge) bridge.onViewChanged(JSON.stringify(v));
  }

  // "Zoomed out" while the view is larger than what gets fetched; returns whether it is.
  function zoomNotice() {
    const n = $("notice"), capped = viewRadiusNm() > MAX_RADIUS_NM;
    if (capped) {
      n.textContent = ow.on ? "Zoomed out — showing 250 nm around center"
        : "Zoomed out — showing a sample of world traffic (OpenSky, updated every minute)";
      n.hidden = false; n.classList.remove("error");
    }
    else if (!n.classList.contains("error")) n.hidden = true;
    return capped;
  }

  // ------------------------------------------------------------ data updates
  function makeIcon(shape) {
    const s = SIZES[shape];
    if (shape === "radar")  // target + leader line (rotated) + data block (filled by render)
      return L.divIcon({className: "ac rt", iconSize: [s, s],
                        html: '<div class="rot"><i class="lead"></i></div><div class="tgt"></div>' +
                              '<div class="db"><div></div><div></div></div>'});
    return L.divIcon({className: "ac", iconSize: [s, s],
                      html: `<div class="rot"><svg><use href="#s-${shape}"/></svg></div>`});
  }

  function refreshRefs(e) {
    e.el = e.marker.getElement();
    e.rot = e.el.firstChild;
    e.svg = e.rot.firstChild;  // the leader line in radar icons
    const db = e.el.querySelector(".db");
    e.db = db ? [db.firstChild, db.lastChild] : null;
    e.color = e.rotation = e.emerg = e.leadPx = e.dbText = e.gnd = null;
  }

  // ATC-style data block, line 2: altitude in hundreds of feet, trend arrow, ground speed.
  function dataBlock(d) {
    const alt = d.on_ground ? "GND" : d.alt_ft == null ? "---" :
      String(Math.max(0, Math.round(d.alt_ft / 100))).padStart(3, "0");
    const v = d.vrate_fpm == null ? "" : d.vrate_fpm > 300 ? "↑" : d.vrate_fpm < -300 ? "↓" : "";
    const gs = d.gs_kt == null ? "" : " " + Math.round(d.gs_kt);
    return [label(d), alt + v + gs];
  }

  // Leader length: distance flown in LEAD_MIN minutes, in screen pixels at the aircraft's latitude.
  function leadPx(d) {
    if (d.on_ground || d.gs_kt == null || d.track_deg == null) return 0;
    return Math.round(Math.min(LEAD_MAX_PX, d.gs_kt / 60 * LEAD_MIN * pxPerNm(d.lat)));
  }
  // Screen pixels per nautical mile at this latitude and the current zoom (Web Mercator).
  const pxPerNm = (lat) => 256 * 2 ** map.getZoom() / 21600 / Math.cos(rad(Math.max(-85, Math.min(85, lat))));

  function renderRadar(e) {
    const d = e.d;
    const px = leadPx(d);
    if (px !== e.leadPx) { e.svg.style.height = `${px}px`; e.leadPx = px; }
    const gnd = !!d.on_ground;
    if (gnd !== e.gnd) { e.el.classList.toggle("gnd", gnd); e.gnd = gnd; }
    const [a, b] = dataBlock(d), key = a + "\n" + b;
    if (key !== e.dbText) { e.db[0].textContent = a; e.db[1].textContent = b; e.dbText = key; }
  }

  function render(e) {
    const d = e.d;
    const shape = shapeFor(d);
    if (shape !== e.shape) {
      e.shape = shape;
      e.marker.setIcon(makeIcon(shape));
      refreshRefs(e);
      e.el.classList.toggle("sel", selected === d.hex);
    }
    if (e.shape === "radar") renderRadar(e);
    else {
      const color = altColor(d);
      if (color !== e.color) { e.svg.style.color = color; e.color = color; }
    }
    const rot = Math.round(e.course ?? 0);
    if (rot !== e.rotation) { e.rot.style.transform = `rotate(${rot}deg)`; e.rotation = rot; }
    if (d.emergency !== e.emerg) {
      e.emerg = d.emergency;
      e.el.classList.toggle("emerg", !!d.emergency);
      e.marker.setZIndexOffset(d.emergency ? 5000 : 0);
    }
    const lbl = label(d);
    if (lbl !== e.label) { e.marker.setTooltipContent(esc(lbl)); e.label = lbl; }
  }

  function update(payload) {
    const now = Date.now();
    for (const d of payload.aircraft) {
      const seen = now - (d.seen_s || 0) * 1000;
      let e = store.get(d.hex);
      if (!e) {
        const marker = L.marker([d.lat, d.lon], {icon: makeIcon(shapeFor(d)), keyboard: false})
          .bindTooltip(esc(label(d)), {direction: "top", offset: [0, -10], className: "ac-tip"})
          .on("click", (ev) => { L.DomEvent.stopPropagation(ev); select(d.hex); });
        marker.addTo(layer);
        e = {d, marker, shape: shapeFor(d), label: label(d), trail: [trailPoint(d)], lastSeen: seen,
             since: seen / 1000, history: null, course: d.track_deg};
        refreshRefs(e);
        store.set(d.hex, e);
      } else {
        if (seen < e.lastSeen) continue;  // older than what we have (e.g. other source)
        const last = e.trail[e.trail.length - 1];
        // No track in the data (some MLAT/TIS-B targets): point the icon where it moved, or keep
        // the last direction. Under ~100 m a GPS jitter would spin the icon.
        e.course = d.track_deg ?? (distNm({lat: last[0], lon: last[1]}, d) > 0.05
          ? (deg(Math.atan2(Math.sin(rad(d.lon - last[1])) * Math.cos(rad(d.lat)),
                            Math.cos(rad(last[0])) * Math.sin(rad(d.lat)) -
                            Math.sin(rad(last[0])) * Math.cos(rad(d.lat)) * Math.cos(rad(d.lon - last[1])))) + 360) % 360
          : e.course);
        if (last[0] !== d.lat || last[1] !== d.lon) {
          e.trail.push(trailPoint(d));
          if (e.trail.length > TRAIL_MAX) e.trail.shift();
          e.marker.setLatLng([d.lat, d.lon]);
        }
        e.d = d;
        e.lastSeen = seen;
      }
      if (e.el.classList.contains("stale")) e.el.classList.remove("stale");
      render(e);
    }
    if (!payload.merge) {
      lastSuccess = now;
      wide = !!payload.wide;
      setError(null);
      const keep = wide && new Set(payload.aircraft.map((d) => d.hex));  // a wide update is the whole set
      for (const [hex, e] of store) {
        if (keep ? !keep.has(hex) && hex !== selected : lastSuccess - e.lastSeen > PRUNE_AFTER_MS) {
          layer.removeLayer(e.marker);
          store.delete(hex);
          if (hex === selected) deselect();
        }
      }
    }
    if (selected && store.has(selected)) { drawTrail(); if (!copying()) showDetails(); }
    overwatchStep();
    Scope.redraw();
    if (bridge) bridge.stats(store.size);
  }

  function tick() {
    const now = Date.now();
    for (const e of store.values()) {
      const stale = now - e.lastSeen > staleMs();
      if (stale !== e.el.classList.contains("stale")) e.el.classList.toggle("stale", stale);
    }
    if (selected && !copying()) showDetails();
  }

  // Text selected in the details (to copy the hex, registration, …): the refresh would replace it.
  const copying = () => { const s = getSelection(); return !s.isCollapsed && $("panel").contains(s.anchorNode); };

  // ------------------------------------------------------------ selection / details
  function select(hex, byOverwatch) {
    if (selected === hex) return;
    deselect(true);
    const e = store.get(hex);
    if (!e) return;
    selected = hex;
    e.el.classList.add("sel");
    e.marker.setZIndexOffset(10000);
    drawTrail();
    drawRoute();
    $("panel").hidden = false;
    $("panel").scrollTop = $("p-fields").scrollTop = 0;  // a new aircraft starts at the top (bottom bar: the fields scroll)
    $("alt-legend").hidden = isRadar();
    showPhoto(e);
    showDetails();
    if (disp.round && !byOverwatch) map.panTo(viewCentre([e.d.lat, e.d.lon]));
    else if (isBar() && !byOverwatch)  // clicked near the bottom: don't leave it under the bar
      map.panInside([e.d.lat, e.d.lon], {paddingBottomRight: [0, map.getSize().y - $("panel").offsetTop + 20]});
    if (bridge && byOverwatch) bridge.overwatchSelect(hex);
    else if (bridge) bridge.select(hex);
    if (!byOverwatch && ow.on && ow.pin) { ow.manual = hex; overwatchStep(); }  // follow the tap
  }

  // × and Esc. With Overwatch tracking the selected aircraft, deselect() would make it pick again
  // (the same one, so the details never closed): here it keeps tracking, without the details, until
  // it locks on to another aircraft or the user taps one. A tap on the map still means "pick again".
  function closeDetails() {
    if (!(ow.on && selected && selected === ow.target)) return deselect();
    deselect(true);
    if (bridge) bridge.select("");
  }

  function deselect(silent) {
    if (!selected) return;
    const e = store.get(selected);
    if (e) { e.el.classList.remove("sel"); e.marker.setZIndexOffset(e.d.emergency ? 5000 : 0); }
    selected = null;
    if (!silent) ow.manual = ow.target = null;  // tap on the map / ×: Overwatch picks again (and selects)
    trailLayer.clearLayers();
    trailCount = 0;
    routeLayer.clearLayers();
    $("panel").hidden = true;
    $("alt-legend").hidden = true;
    $("tip").hidden = true;  // touch screens never send the mouseleave that hides it
    showPhoto(null);
    if (bridge && !silent) bridge.select("");
    if (!silent && ow.on) overwatchStep();  // pick again now, not at the next poll
  }

  // ------------------------------------------------------------ trail + flight history
  // history = positions of the current flight from before this session saw the aircraft,
  // fetched by Python when an aircraft is selected: {state, pts: [[lat, lon, alt, gnd]], start, error}
  const trailPoint = (d) => [d.lat, d.lon, d.alt_ft ?? null, !!d.on_ground];
  function setHistory(hex, h) {
    const e = store.get(hex);
    if (!e) return;
    if (h.loading) e.history = {state: "loading"};
    else if (h.off) e.history = {state: "off", pts: []};
    else if (h.error) e.history = {state: "error", error: h.error};
    else {
      // keep only what happened before our own trail starts; thin out very long flights
      let pts = h.points.filter((p) => p[0] < e.since - 1);
      const step = Math.ceil(pts.length / 4000);
      if (step > 1) pts = pts.filter((_, i) => i % step === 0 || i === pts.length - 1);
      // a missing altitude in a trace means "on the ground" (readsb) or unknown (OpenSky)
      e.history = {state: "ok", pts: pts.map((p) => [p[1], p[2], p[3] ?? null, p[3] == null]),
                   start: h.points.length ? h.points[0][0] : null};
    }
    if (hex === selected) { drawTrail(); showDetails(); }
  }

  // Map look: the trail is coloured by altitude like the markers, one polyline per 1,000 ft
  // band, over a dark casing so light colours stay visible on the map. Radar look: one green line.
  const RADAR_TRAIL = "#9dffb4";
  const trailColor = (p) => altColor({on_ground: p[3], alt_ft: p[2] == null ? null : Math.round(p[2] / 1000) * 1000});

  // Chaikin corner cutting, drawing only: polled positions are ~5 s apart, so turns came out
  // as visible corners. Segments over 5 km (coverage gaps) stay straight; both ends are kept.
  function smoothTrail(pts) {
    for (let pass = 0; pass < 2 && pts.length > 2; pass++) {
      const out = [pts[0]];
      for (let i = 0; i < pts.length - 1; i++) {
        const a = pts[i], b = pts[i + 1];
        if (L.latLng(a[0], a[1]).distanceTo([b[0], b[1]]) > 5000) { out.push(a, b); continue; }
        out.push([.75 * a[0] + .25 * b[0], .75 * a[1] + .25 * b[1], ...a.slice(2)],
                 [.25 * a[0] + .75 * b[0], .25 * a[1] + .75 * b[1], ...b.slice(2)]);
      }
      out.push(pts[pts.length - 1]);
      pts = out;
    }
    return pts;
  }

  function drawTrail() {
    trailLayer.clearLayers();
    trailCount = 0;
    const e = store.get(selected);
    if (!e) return;
    const hist = e.history && e.history.state === "ok" ? e.history.pts : [];
    const raw = hist.length ? hist.concat(e.trail) : e.trail;
    trailCount = raw.length;
    const pts = smoothTrail(raw);
    const line = (latlngs, color, weight, opacity) =>
      L.polyline(latlngs, {color, weight, opacity, interactive: false}).addTo(trailLayer);
    const ll = (p) => [p[0], p[1]];
    if (isRadar()) { line(pts.map(ll), RADAR_TRAIL, 2.5, .7); return; }
    line(pts.map(ll), "#1d232b", 5, .35);
    let run = [], color = null;
    for (const p of pts) {
      const c = trailColor(p);
      if (c !== color && run.length) {
        run.push(ll(p));  // close the gap: the segment into p keeps the old colour
        line(run, color, 3, .95);
        run = [];
      }
      color = c;
      run.push(ll(p));
    }
    if (run.length > 1) line(run, color, 3, .95);
  }

  function historyText(e) {
    const h = e.history;
    if (!h || h.state === "loading") return "loading…";
    if (h.state === "error") return `not available (${h.error})`;
    if (h.state === "off") return "only since this session (Overwatch doesn't load history)";
    const start = h.start != null ? h.start : e.since;
    const mins = Math.max(0, Math.round((Date.now() / 1000 - start) / 60));
    const t = new Date(start * 1000).toLocaleTimeString([], {hour: "2-digit", minute: "2-digit"});
    return h.pts.length ? `since ${t} (${mins >= 60 ? Math.floor(mins / 60) + " h " : ""}${mins % 60} min)`
                        : "only since this session";
  }

  // ------------------------------------------------------------ flight route
  // route = usual origin/destination for the callsign, looked up by Python on select:
  // {state: "loading"|"none"|"error"|"ok", route, plausible, error, source}
  function setRoute(hex, r) {
    const e = store.get(hex);
    if (!e) return;
    if (r.loading) e.route = {state: "loading"};
    else if (r.error) e.route = {state: "error", error: r.error};
    else if (!r.route) e.route = {state: "none"};
    else e.route = {state: "ok", route: r.route, plausible: r.plausible !== false, source: r.source};
    if (hex === selected) { drawRoute(); showDetails(); }
  }

  const rad = (x) => x * Math.PI / 180, deg = (x) => x * 180 / Math.PI;

  function distNm(a, b) {
    const p1 = rad(a.lat), p2 = rad(b.lat), dp = p2 - p1, dl = rad(b.lon - a.lon);
    const h = Math.sin(dp / 2) ** 2 + Math.cos(p1) * Math.cos(p2) * Math.sin(dl / 2) ** 2;
    return 2 * 3440.065 * Math.asin(Math.min(1, Math.sqrt(h)));
  }

  // The point nm away from lat/lon on bearing brg (great circle): [lat, lon].
  function destination(lat, lon, brg, nm) {
    const d = nm / 3440.065, p1 = rad(lat), t = rad(brg);
    const p2 = Math.asin(Math.sin(p1) * Math.cos(d) + Math.cos(p1) * Math.sin(d) * Math.cos(t));
    const l2 = rad(lon) + Math.atan2(Math.sin(t) * Math.sin(d) * Math.cos(p1),
                                     Math.cos(d) - Math.sin(p1) * Math.sin(p2));
    return [deg(p2), deg(l2)];
  }

  // Nearest area control centre (web/data/acc.js) within maxNm: {name, lat, lon, prefix, nm} or null.
  function nearestAcc(c, maxNm) {
    let best = null;
    for (const [name, lat, lon, prefix] of window.SQUAWK_ACC || []) {
      const nm = distNm(c, {lat, lon});
      if (!best || nm < best.nm) best = {name, lat, lon, prefix, nm};
    }
    return best && best.nm <= maxNm ? best : null;
  }

  // Points along the great circle a -> b, longitudes unwrapped so the line never jumps 360°.
  function greatCircle(a, b) {
    const p1 = rad(a.lat), l1 = rad(a.lon), p2 = rad(b.lat), l2 = rad(b.lon);
    const d = distNm(a, b) / 3440.065;
    if (d < 1e-6) return [[a.lat, a.lon]];
    const n = Math.max(2, Math.min(128, Math.ceil(d * 64)));
    const out = [];
    let prevLon = null;
    for (let i = 0; i <= n; i++) {
      const f = i / n, A = Math.sin((1 - f) * d) / Math.sin(d), B = Math.sin(f * d) / Math.sin(d);
      const x = A * Math.cos(p1) * Math.cos(l1) + B * Math.cos(p2) * Math.cos(l2);
      const y = A * Math.cos(p1) * Math.sin(l1) + B * Math.cos(p2) * Math.sin(l2);
      const z = A * Math.sin(p1) + B * Math.sin(p2);
      let lon = deg(Math.atan2(y, x));
      if (prevLon !== null) while (lon - prevLon > 180) lon -= 360;
      if (prevLon !== null) while (prevLon - lon > 180) lon += 360;
      prevLon = lon;
      out.push([deg(Math.atan2(z, Math.sqrt(x * x + y * y))), lon]);
    }
    return out;
  }

  function routeStops(r) {
    return [r.origin].concat(r.midpoint ? [r.midpoint] : [], [r.destination]);
  }
  const apCode = (a) => a.iata || a.icao || "?";

  function drawRoute() {
    routeLayer.clearLayers();
    const e = store.get(selected);
    if (!e || !e.route || e.route.state !== "ok") return;
    const stops = routeStops(e.route.route);
    const color = e.route.plausible ? (isRadar() ? "#4dd0e1" : "#3b5bdb") : (isRadar() ? "#ffb02e" : "#c77c02");
    for (let i = 0; i < stops.length - 1; i++) {
      L.polyline(greatCircle(stops[i], stops[i + 1]), {color, weight: 2, opacity: .7,
                 dashArray: "6 6", interactive: false}).addTo(routeLayer);
    }
    for (const a of stops) {
      L.circleMarker([a.lat, a.lon], {radius: 5, color, weight: 2, fillColor: isRadar() ? "#000" : "#fff", fillOpacity: 1})
        .bindTooltip(esc(apCode(a)), {permanent: true, direction: "top", offset: [0, -6],
                                      className: "airport-label"})
        .addTo(routeLayer);
    }
  }

  function airportText(a) {
    const codes = [a.iata, a.icao].filter(Boolean).join(" / ");
    return (a.name || apCode(a)) + (codes ? ` (${codes})` : "") + (a.country ? `, ${a.country}` : "");
  }

  function routeRows(e) {
    const rt = e.route;
    if (!rt) return [];
    if (rt.state === "loading") return [["Route", "loading…"]];
    if (rt.state === "none") return e.d.callsign ? [["Route", "unknown"]] : [];
    if (rt.state === "error") return [["Route", `not available (${rt.error})`]];
    const r = rt.route, rows = [["From", airportText(r.origin)]];
    if (r.midpoint) rows.push(["Via", airportText(r.midpoint)]);
    rows.push(["To", airportText(r.destination)]);
    if (r.airline) rows.push(["Airline", r.airline.name + (r.callsign_iata ? ` · ${r.callsign_iata}` : "")]);
    if (rt.plausible && !e.d.on_ground) {
      const nm = distNm(e.d, r.destination);
      rows.push(["Remaining", `≈ ${fmt(nm)} nm · ${fmt(nm * 1.852)} km (direct)`]);
    }
    return rows;
  }

  function showRouteHeader(e) {
    const rt = e.route, box = $("p-route"), credit = $("p-credit");
    const ok = rt && rt.state === "ok";
    box.hidden = !ok;
    credit.hidden = !ok;
    if (!ok) return;
    const r = rt.route;
    $("p-route-from").textContent = apCode(r.origin);
    $("p-route-to").textContent = (r.midpoint ? apCode(r.midpoint) + " → " : "") + apCode(r.destination);
    $("p-route-cities").textContent = routeStops(r).map((a) => a.city || a.name || apCode(a)).join(" → ");
    box.classList.toggle("unconf", !rt.plausible);
    credit.textContent = `Route: usual route for this callsign, from ${rt.source}` +
      (rt.plausible ? " — may be inaccurate." : " — doesn't match the aircraft's position.");
  }

  // ------------------------------------------------------------ aircraft photo
  // photo = thumbnail looked up by Python on select (off by default):
  // {state: "off"|"loading"|"none"|"error"|"ok", src (data: URL), photographer, link, source}
  function setPhoto(hex, p) {
    const e = store.get(hex);
    if (!e) return;
    if (p.off) e.photo = {state: "off"};
    else if (p.loading) e.photo = {state: "loading"};
    else if (p.error) e.photo = {state: "error", error: p.error, source: p.source};
    else if (!p.photo) e.photo = {state: "none", source: p.source};
    else e.photo = {state: "ok", ...p.photo};
    if (hex === selected) showPhoto(e);
  }

  // Rendered on select and on new data only, not every second with the other fields.
  function showPhoto(e) {
    const box = $("p-photo"), img = box.querySelector("img"), msg = box.querySelector(".msg"),
          a = box.querySelector("a"), ph = e && e.photo;
    box.hidden = !ph || ph.state === "off";
    if (box.hidden) { img.removeAttribute("src"); return; }
    const ok = ph.state === "ok" && /^data:image\/(jpeg|png);base64,/.test(ph.src) &&
               /^https:\/\//.test(ph.link);
    box.classList.toggle("nophoto", !ok && ph.state !== "loading");
    img.hidden = !ok && ph.state !== "loading";
    if (ok) {
      if (img.getAttribute("src") !== ph.src) img.src = ph.src;
      msg.textContent = `© ${ph.photographer} · `;
      a.textContent = `${ph.source} ↗`;
      a.href = ph.link;
      a.title = "Open the photo page in your browser";
      a.hidden = false;
      return;
    }
    img.removeAttribute("src");
    a.hidden = true;
    a.removeAttribute("href");
    msg.textContent = ph.state === "loading" ? "loading photo…" :
      ph.state === "error" ? `photo not available (${ph.error})` : `no photo on ${ph.source}`;
  }

  // Where to centre the map so that pos shows up where a selected aircraft belongs: the middle,
  // or on a round screen the middle of the part above the details band (bottom third).
  function viewCentre(pos, zoom) {
    if (!disp.round) return L.latLng(pos);
    const z = zoom ?? map.getZoom();
    return map.unproject(map.project(pos, z).add([0, map.getSize().y * 0.18]), z);
  }

  function focus(hex) {
    const e = store.get(hex);
    if (!e) return;
    const z = Math.max(map.getZoom(), 9);
    map.setView(viewCentre([e.d.lat, e.d.lon], z), z);
    select(hex);
  }

  const SQUAWK_NAMES = {"7500": "hijack", "7600": "radio failure", "7700": "emergency"};
  // hover explanations; codes outside 7500/7600/7700 differ by region, so the region is named
  const SQUAWK_HELP = {
    "7500": "Hijack: unlawful interference with the aircraft.",
    "7600": "Radio failure: the crew can't talk to air traffic control.",
    "7700": "General emergency, e.g. a medical or technical problem.",
    "7000": "Europe: flying under visual flight rules without an air traffic control service.",
    "1200": "US / Canada: flying under visual flight rules.",
    "2000": "Entering radar airspace without an assigned code yet, e.g. after an oceanic crossing.",
    "1000": "Europe: instrument flight identified by its Mode S callsign instead of a unique code.",
    "7400": "Drone (UAV) that has lost its control link.",
    "7004": "Some European countries: aerobatics or display flying.",
  };
  const SQUAWK_ASSIGNED = "Transponder code assigned by air traffic control so controllers can pick this flight out on radar.";
  // Region for the code tables = country of the nearest control centre. shortcut: wrong near
  // borders; upgrade to FIR polygons if that confuses users.
  const SQUAWK_REGION_NM = 400;

  // What d.squawk means where the aircraft is, from web/data/squawk.js (tools/make_squawk.py).
  function squawkInfo(d) {
    const c = d.squawk, db = window.SQUAWK_CODES;
    if (!c || !/^[0-7]{4}$/.test(c)) return null;
    const lines = SQUAWK_HELP[c] ? [SQUAWK_HELP[c]] : [];
    const acc = db ? nearestAcc(d, SQUAWK_REGION_NM) : null, p = acc ? acc.prefix : "";
    const hit = (rows) => rows.filter((r) => r[0] <= c && c <= r[1]);
    const name = (u) => db.names[u] || (db.names[u.slice(0, 2)] ? `${db.names[u.slice(0, 2)]} (${u})` : u);
    const names = (us) => {
      const n = [...new Set(us.split(" ").filter(Boolean).map(name))];
      return n.length > 4 ? `${n.slice(0, 4).join(", ")} and ${n.length - 4} more` : n.join(", ");
    };
    const local = [];
    if (p === "K") local.push(...hit(db.us).slice(0, 1).map((r) => `USA: ${r[2]}`));
    else if (p && p !== "C") {
      if (p === "EG") local.push(...hit(db.uk).slice(0, 2).map((r) => `UK: ${r[2]}`));
      if (p === "ED" || p === "EDYY") local.push(...hit(db.de).map((r) => `Germany: ${r[2]}`));
      if (!(p === "EG" && local.length)) {
        for (const [, , pa, units, ar, by, use, remark] of hit(db.eu)) {
          const here = units.split(" ").filter((u) => u.startsWith(p) || p.startsWith(u)).join(" ");
          if (!here) continue;
          let t = ar === "R" ? `assigned by ${by.includes(" ") ? "one of " : ""}${names(by) || "another country"}; the flight keeps it in ${names(here)}.`
            : pa === "CCAMS" ? `assigned centrally by EUROCONTROL (CCAMS) for flights in ${names(here)}.`
            : `${names(here)} assigns this code${use ? ` (${use})` : ""}.`;
          if (remark) t += ` ${remark}.`;
          t = `Europe: ${t}`;
          if (!local.includes(t) && local.length < 3) local.push(t);
        }
        if (!local.length) {
          const owners = hit(db.eu).filter((r) => r[4] === "A").map((r) => r[3]).join(" ");
          if (owners) local.push(`Europe: this code block belongs to ${names(owners)}; which one applies depends on where the flight is.`);
        }
      }
    }
    if (local.length) lines.push(...local, `(Region from the nearest control centre: ${acc.name}.)`);
    if (!lines.length || (!SQUAWK_HELP[c] && !local.length)) lines.push(SQUAWK_ASSIGNED);
    return lines.join("\n");
  }
  const POS_HELP = {
    "ADS-B": "The aircraft broadcasts its own GPS position.",
    "ADS-R": "ADS-B position relayed by a ground station (US, from the 978 MHz UAT link).",
    "TIS-B": "Position from ground radar, rebroadcast by a ground station.",
    "ADS-C": "Position reported by satellite datalink, typically over oceans. Updates are infrequent.",
    "MLAT": "Position triangulated by several receivers from signal arrival times; the aircraft sends no GPS position.",
    "Mode S": "Only Mode S replies were received; the position is estimated.",
  };
  const HELP = {
    Category: "ADS-B emitter category broadcast by the transponder: a size and wake turbulence class.",
    "ICAO hex": "24-bit transponder address. It belongs to the airframe, not to the flight.",
    Callsign: "Flight identity set by the crew: airline ICAO code plus flight number, or the registration.",
    Altitude: "Barometric altitude, referenced to standard pressure (1013.25 hPa). Not the true height above ground.",
    "GPS altitude": "Geometric height from satellite navigation. Differs from the barometric altitude depending on the weather.",
    "Selected alt.": "Altitude the crew has set on the autopilot: where the aircraft is climbing or descending to.",
    "Ground speed": "Speed over the ground, including the effect of wind.",
    Airspeed: "IAS: indicated airspeed, what the pilots fly by. TAS: true speed through the air. M: Mach, fraction of the speed of sound.",
    "Vertical rate": "Rate of climb (↑) or descent (↓).",
    Track: "Direction of movement over the ground. With wind this differs from where the nose points.",
    Wind: "Calculated from airspeed, heading and ground speed, so it's an estimate.",
    "Outside temp.": "Calculated from Mach number and true airspeed, so it's an estimate.",
    "Last seen": "Time since the last position update from the data source.",
  };
  const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  // ADS-B emitter categories (weights are maximum take-off weight)
  const CATEGORIES = {A1: "light (< 7 t)", A2: "small (7–34 t)", A3: "large (34–136 t)",
    A4: "large, high vortex (B757)", A5: "heavy (> 136 t)", A6: "high performance",
    A7: "rotorcraft", B1: "glider", B2: "lighter than air", B3: "parachutist",
    B4: "ultralight", B6: "drone (UAV)", B7: "space vehicle", C1: "emergency vehicle",
    C2: "service vehicle", C3: "obstacle"};
  const SECTION = "#";  // a row with this key starts a section

  function showDetails() {
    const e = store.get(selected);
    if (!e) return;
    const d = e.d;
    $("p-callsign").textContent = d.callsign || d.hex.toUpperCase();
    $("p-sub").textContent = [d.reg, d.desc || d.type].filter(Boolean).join(" · ") || "Unknown aircraft";
    const age = Math.max(0, (Date.now() - e.lastSeen) / 1000);
    const badges = [];
    if (d.emergency) badges.push(`<span class="emerg" data-tip="${esc(SQUAWK_HELP[d.squawk] || "The aircraft reports an emergency.")}">` +
                                 `${(SQUAWK_NAMES[d.squawk] || "emergency").toUpperCase()}</span>`);
    if (d.military) badges.push('<span class="mil" data-tip="Flagged as military by the data source">MILITARY</span>');
    if (d.on_ground) badges.push('<span class="gnd" data-tip="The transponder reports that the aircraft is on the ground">ON GROUND</span>');
    if (age > staleMs() / 1000) badges.push('<span class="stale" data-tip="No update for a while; the position may be out of date">STALE</span>');
    if (e.route && e.route.state === "ok" && !e.route.plausible)
      badges.push('<span class="unconf" data-tip="The aircraft is far from this route">ROUTE UNCONFIRMED</span>');
    showRouteHeader(e);
    $("p-badges").innerHTML = badges.join("");

    const dash = "—", air = !d.on_ground;
    const ftm = (ft) => `${fmt(ft)} ft · ${fmt(ft * 0.3048)} m`;
    const alt = d.on_ground ? "Ground" : d.alt_ft == null ? dash : ftm(d.alt_ft);
    const gs = d.gs_kt == null ? dash : `${fmt(d.gs_kt)} kt · ${fmt(d.gs_kt * 1.852)} km/h`;
    const vr = d.vrate_fpm == null ? dash :
      `${d.vrate_fpm > 0 ? "↑ " : d.vrate_fpm < 0 ? "↓ " : ""}${fmt(Math.abs(d.vrate_fpm))} ft/min · ${fmt(Math.abs(d.vrate_fpm) * 0.00508, 1)} m/s`;
    const hdg = d.track_deg == null ? dash : `${fmt(d.track_deg)}° ${COMPASS[Math.round(d.track_deg / 45) % 8]}`;
    const sq = d.squawk ? d.squawk + (SQUAWK_NAMES[d.squawk] ? ` (${SQUAWK_NAMES[d.squawk]})` : "") : dash;
    const type = d.desc && d.type ? `${d.desc} (${d.type})` : d.desc || d.type || dash;
    const cat = d.category ? d.category + (CATEGORIES[d.category] ? ` · ${CATEGORIES[d.category]}` : "") : null;
    const speeds = [d.ias_kt != null && `IAS ${fmt(d.ias_kt)} kt`, d.tas_kt != null && `TAS ${fmt(d.tas_kt)} kt`,
                    d.mach != null && `M ${fmt(d.mach, 2)}`].filter(Boolean).join(" · ");
    const wind = d.wind_dir != null && d.wind_kt != null && air ?
      `from ${String(Math.round(d.wind_dir) % 360).padStart(3, "0")}° at ${fmt(d.wind_kt)} kt · ${fmt(d.wind_kt * 1.852)} km/h` : null;
    const rows = [
      [SECTION, "Aircraft"],
      ["Type", type],
      ["Category", cat],
      ["Registration", d.reg || dash],
      ["Built", d.year],
      ["Operator", d.operator],
      ["ICAO hex", d.hex.toUpperCase()],
      [SECTION, "Flight"],
      ["Callsign", d.callsign || dash],
      ...routeRows(e),
      ["Squawk", sq, squawkInfo(d)],
      [SECTION, "Now"],
      ["Altitude", alt],
      ["GPS altitude", air && d.alt_geom_ft != null ? ftm(d.alt_geom_ft) : null],
      ["Selected alt.", air && d.sel_alt_ft != null ? ftm(Math.round(d.sel_alt_ft / 100) * 100) : null],
      ["Ground speed", gs],
      ["Airspeed", air && speeds ? speeds : null],
      ["Vertical rate", vr],
      ["Track", hdg],
      ["Wind", wind],
      ["Outside temp.", air && d.oat_c != null ? `${fmt(d.oat_c)} °C` : null],
      [SECTION, "Position"],
      ["Position", `${d.lat.toFixed(4)}, ${d.lon.toFixed(4)}`],
      ["Position from", d.pos_source, POS_HELP[d.pos_source]],
      ["Last seen", `${fmt(age)} s ago`],
      ["Flight path", historyText(e)],
      ["Source", d.source],
    ].filter((r) => r[1] != null);
    $("p-now").replaceChildren(...[  // round screen only (CSS)
      ["Alt", d.alt_ft == null && !d.on_ground ? dash : owAlt(d)], ["Speed", d.gs_kt == null ? dash : `${fmt(d.gs_kt)} kt`],
      ["Track", d.track_deg == null ? dash : `${fmt(d.track_deg)}°`], ["Squawk", d.squawk || dash],
    ].map(([k, v]) => {
      const c = document.createElement("div");
      c.textContent = v;
      c.dataset.k = k;  // label via CSS ::before
      return c;
    }));
    // one <tbody> per section: the bottom bar sets them side by side (style.css)
    $("p-fields").innerHTML = rows
      .filter((r, i) => r[0] !== SECTION || (rows[i + 1] && rows[i + 1][0] !== SECTION))
      .map(([k, v, tip = HELP[k]], i) => k === SECTION ? `${i ? "</tbody>" : ""}<tbody><tr class="sec"><th colspan="2">${esc(v)}</th></tr>`
        : `<tr${tip ? ` data-tip="${esc(tip)}"` : ""}><th>${esc(k)}</th><td>${esc(v)}</td></tr>`).join("") + "</tbody>";
  }

  // One persistent tooltip: showDetails() rebuilds the table every second, which would kill a native title tooltip.
  function initTips() {
    const tip = $("tip"), panel = $("panel");
    panel.addEventListener("mouseover", (ev) => {
      const t = ev.target.closest("[data-tip]");
      if (!t) { tip.hidden = true; return; }
      tip.textContent = t.dataset.tip;
      tip.hidden = false;
      tip.style.left = "";  // set only for the bottom bar
      const r = t.getBoundingClientRect(), p = panel.getBoundingClientRect();
      if (isBar()) {  // above the bar, at the hovered row (left of the panel is off-screen)
        tip.style.right = "auto";
        tip.style.left = `${Math.max(4, Math.min(r.left, window.innerWidth - tip.offsetWidth - 4))}px`;
        tip.style.top = `${Math.max(4, p.top - tip.offsetHeight - 6)}px`;
        return;
      }
      if (disp.round) {  // above the panel (CSS centres it): left of it is outside the circle
        tip.style.top = `${Math.max(4, p.top - tip.offsetHeight - 6)}px`;
        return;
      }
      tip.style.right = `${window.innerWidth - p.left + 6}px`;  // left of the panel, never over the values
      tip.style.top = `${Math.min(r.top, window.innerHeight - tip.offsetHeight - 4)}px`;
    });
    panel.addEventListener("mouseleave", () => { tip.hidden = true; });
  }

  // ------------------------------------------------------------ Overwatch
  // A pin and a watch circle: the best fresh aircraft inside gets selected and kept centred.
  // Best = inside a priority inner circle (smallest first), then a trigger match, then any;
  // closest within the same tier. The target stays unless something of a better tier shows
  // up (no flip-flopping); empty circle = standby view. Inner circles list what's inside.
  // cfg from Python: {on, pin: [lat, lon] | null, radius_nm, zoom, centered,
  //                   circles: [{name, radius_m, priority}], triggers: ["military", ...]}
  let ow = {on: false, pin: null, radius_nm: 25, zoom: 11, circles: [], triggers: [],
            target: null, standby: false, manual: null, userZoom: false};
  let owZoom = null;  // the zoom Overwatch last set; any other zoom change while it runs is the user's
  // Overwatch's own choice z, or the current zoom once the user zoomed (until a mode change)
  const owZoomTo = (z) => (owZoom = ow.userZoom ? map.getZoom() : z);
  const OW_TRIGGERS = {
    military: (d) => d.military, fastjet: (d) => d.category === "A6",
    supersonic: (d) => d.mach != null && d.mach >= 1, emergency: (d) => d.emergency,
  };
  const OW_TRIGGER_TEXT = {military: "military", fastjet: "fast jet", supersonic: "supersonic",
                           emergency: "emergency"};

  // One-button bar under the zoom buttons. ◎ (pin-control): back to the pin, zoom unchanged;
  // shown only while Overwatch is off (when on, Overwatch decides where the map goes).
  // ⌖ (centred-control): toggles Overwatch's Centred mode; shown only while Overwatch is on.
  let pinControl = null, centredControl = null;
  const MapButton = L.Control.extend({
    options: {position: "topleft"},
    onAdd() {
      const o = this.options;
      const bar = L.DomUtil.create("div", `leaflet-bar leaflet-control ${o.cls}`);
      const a = L.DomUtil.create("a", "", bar);
      a.href = "#";
      a.title = o.title;
      a.setAttribute("role", "button");
      a.setAttribute("aria-label", a.title);
      a.innerHTML = o.icon;  // static markup from this file, never data
      L.DomEvent.disableClickPropagation(bar);
      L.DomEvent.on(a, "click", (ev) => { L.DomEvent.preventDefault(ev); o.click(); });
      bar.hidden = true;
      return bar;
    },
  });
  // Pin centred at the current zoom (standby, Centred, ◎), also after the map was dragged. On a
  // round screen with the details band open, in the part above the band (like viewCentre).
  function fitPin() {
    const c = disp.round && selected ? viewCentre(ow.pin) : L.latLng(ow.pin);
    if (map.latLngToContainerPoint(c).distanceTo(map.getSize().divideBy(2)) > 2) map.panTo(c);
  }

  function setOverwatch(cfg) {
    // Centred is left out: it changes only the view, so the target and a tapped pick stay
    const key = (o) => JSON.stringify([o.pin, o.radius_nm, o.on, o.circles, o.triggers]);
    const before = key(ow), wasCentred = !!ow.centered, zoomWas = ow.zoom;
    Object.assign(ow, cfg);
    // mode or Tracking zoom changed: Overwatch zooms again
    if (key(ow) !== before || wasCentred !== !!ow.centered || ow.zoom !== zoomWas) ow.userZoom = false;
    if (key(ow) !== before) {  // start over; drop the selection only if Overwatch made it
      const ours = ow.target && ow.target === selected;
      ow.target = null; ow.standby = false; ow.manual = null;
      if (ours) deselect();  // after the reset: deselect() picks again with the new settings
    }
    const t = wasCentred && !ow.centered && ow.on && ow.target && store.get(ow.target);
    if (t) { const z = owZoomTo(ow.zoom); map.setView(viewCentre([t.d.lat, t.d.lon], z), z); }  // Centred off: back to tracking
    owLayer.clearLayers();
    if (pinControl) pinControl.getContainer().hidden = !ow.pin || ow.on;
    if (centredControl) {
      const c = centredControl.getContainer();
      c.hidden = !ow.pin || !ow.on;
      c.classList.toggle("active", !!ow.centered);
      c.firstChild.setAttribute("aria-pressed", String(!!ow.centered));
    }
    if (ow.pin) {
      const style = isRadar() ? {color: "#6eff96"} : {color: "#d0306a"};
      const opacity = ow.on ? 0.9 : 0.4;
      L.circle(ow.pin, {...style, radius: ow.radius_nm * NM, weight: 2, dashArray: "6 6", fill: false,
                        interactive: false, opacity}).addTo(owLayer);
      for (const c of ow.circles)
        L.circle(ow.pin, {...style, radius: c.radius_m, weight: 1.5, fill: false,
                          interactive: false, opacity}).addTo(owLayer);
      L.circleMarker(ow.pin, {...style, radius: 6, weight: 2, fillColor: "#fff", fillOpacity: 1,
                              interactive: false}).addTo(owLayer);
    }
    overwatchStep();
  }

  // Tier of one aircraft at distance m from the pin: [tier, why]; lower wins.
  // Priority circles are sorted smallest first, so the innermost one wins.
  function owTier(e, m) {
    const prio = ow.circles.filter((c) => c.priority).sort((a, b) => a.radius_m - b.radius_m);
    const i = prio.findIndex((c) => m <= c.radius_m);
    if (i >= 0) return [i, `in ${prio[i].name}`];
    const trig = ow.triggers.find((t) => OW_TRIGGERS[t] && OW_TRIGGERS[t](e.d));
    if (trig) return [prio.length, `${OW_TRIGGER_TEXT[trig]} in range`];
    return [prio.length + 1, null];
  }

  const owAlt = (d) => d.on_ground ? "GND" : d.alt_ft == null ? "alt ?" :
    d.alt_ft >= 18000 ? `FL${String(Math.round(d.alt_ft / 100)).padStart(3, "0")}` : `${fmt(d.alt_ft)} ft`;

  function overwatchStep() {
    const st = $("ow-status");
    const on = ow.on && ow.pin && map;
    if (!on) {
      for (const e of store.values()) if (e.el) e.el.classList.remove("ow-in");
      st.hidden = true;
      return;
    }
    const pin = L.latLng(ow.pin), now = Date.now(), r = ow.radius_nm * NM;
    const dist = (e) => now - e.lastSeen > STALE_AFTER_MS ? Infinity : map.distance(pin, [e.d.lat, e.d.lon]);
    const inner = ow.circles.map(() => []);
    let best = null, bestTier = Infinity, bestM = Infinity, bestWhy = null;
    for (const e of store.values()) {
      const m = dist(e);
      let inAny = false;
      ow.circles.forEach((c, i) => { if (m <= c.radius_m) { inner[i].push([m, e]); inAny = true; } });
      if (e.el) e.el.classList.toggle("ow-in", inAny);
      if (m > r) continue;
      const [tier, why] = owTier(e, m);
      if (tier < bestTier || (tier === bestTier && m < bestM)) { best = e; bestTier = tier; bestM = m; bestWhy = why; }
    }
    let t = ow.target && store.get(ow.target);
    if (t && dist(t) <= r && owTier(t, dist(t))[0] <= bestTier) best = t;  // sticky
    // An aircraft the user tapped wins, inside the circle or not, until it drops out of the data.
    const mine = ow.manual && store.get(ow.manual);
    if (mine && dist(mine) !== Infinity) { best = mine; bestWhy = null; } else ow.manual = null;
    const extra = ow.circles.map((c, i) => inner[i].length &&
      `${c.name}: ` + inner[i].sort((a, b) => a[0] - b[0]).map(([, e]) => `${label(e.d)} ${owAlt(e.d)}`).join(", "))
      .filter(Boolean);
    const lines = (head, ...rest) => {  // bold state line, then details; text nodes only
      const b = document.createElement("b");
      b.textContent = head;
      st.replaceChildren(b, ["", ...rest, ...extra].join("\n"));
    };
    if (best) {
      const pos = [best.d.lat, best.d.lon];
      if (best.d.hex !== ow.target) {  // lock on
        ow.target = best.d.hex;
        ow.standby = false;
        if (!ow.centered) { const z = owZoomTo(ow.zoom); map.setView(viewCentre(pos, z), z); }
        select(best.d.hex, true);
        if (bestWhy) toast(`Overwatch: ${label(best.d)} ${bestWhy}`);
      } else if (!ow.centered) map.panTo(viewCentre(pos));
      if (ow.centered) fitPin();
      lines(`${best === mine ? "Following your pick" : "Tracking"} ${label(best.d)}`,
            `${fmt(dist(best) / NM, 1)} nm from pin · ${owAlt(best.d)}`);
    } else {
      if (ow.target && ow.target === selected) deselect();
      ow.target = null;
      ow.standby = true;
      fitPin();  // standby
      lines(`Standby, watching ${ow.radius_nm} nm`);
    }
    st.hidden = false;
  }

  // ------------------------------------------------------------ messages
  function setError(msg) {
    const n = $("notice");
    if (msg) {
      n.textContent = `⚠ ${msg} — showing last known data`;
      n.classList.add("error");
      n.hidden = false;
    } else if (n.classList.contains("error")) {
      n.classList.remove("error");
      n.hidden = true;
      if (tilesFailed) {  // back online: Leaflet never retries a failed tile by itself
        tilesFailed = false;
        tiles.redraw();
      }
      if (map) zoomNotice();
    }
  }

  let toastTimer = null;
  function toast(msg) {
    const t = $("toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { t.hidden = true; }, 4000);
  }

  function stats() {
    return {count: store.size, selected, markers: layer ? layer.getLayers().length : 0,
            style: disp.style};
  }

  // ------------------------------------------------------------ smooth movement (dead reckoning)
  // Settings → Display → Smooth movement (off by default). Between polls each airborne aircraft near
  // the view flies on along its track at its ground speed; the next poll puts it on the reported
  // position again. Only the marker moves: trail, details and Overwatch keep the reported position.
  // shortcut: no blending, so a turning aircraft snaps back on each poll and the trail ends a little
  // behind the marker; blend towards the new position if that bothers users.
  const GLIDE_MAX_S = 30, GLIDE_WIDE_MAX_S = 90;  // the wide view gets a snapshot only every minute
  const GLIDE_MIN_MS = 50, GLIDE_MAX_MS = 1000;  // 20 steps a second at most, one at least
  let glideFrame = null, glideLast = 0, zooming = false, glideMs = 0, glideMoved = 0;  // last pass, for perf checks

  function glide(t) {
    glideFrame = requestAnimationFrame(glide);
    if (zooming) return;  // Leaflet animates the zoom itself
    // A step about every pixel an airliner (450 kt) moves: each step repaints the markers, which
    // costs ~50 ms with 2,000 of them in software rendering, so zoomed out steps are rare.
    const c = map.getCenter(), pxPerS = 450 / 3600 * pxPerNm(c.lat);
    if (t - glideLast < Math.min(GLIDE_MAX_MS, Math.max(GLIDE_MIN_MS, 1000 / pxPerS))) return;
    glideLast = t;
    const t0 = performance.now();
    glideMoved = 0;
    const now = Date.now(), near = map.getBounds().pad(0.2), cap = wide ? GLIDE_WIDE_MAX_S : GLIDE_MAX_S;
    for (const e of store.values()) {
      const d = e.d, age = now - e.lastSeen;
      if (!near.contains([d.lat, d.lon])) continue;
      // stale or not moving: the reported position, never a guess
      const fly = !d.on_ground && d.gs_kt != null && d.track_deg != null && age <= staleMs();
      const to = L.latLng(fly ? destination(d.lat, d.lon, d.track_deg, d.gs_kt * Math.min(age / 1000, cap) / 3600)
                              : [d.lat, d.lon]);
      // only when it moved a pixel or more: at low zoom most frames move nothing
      if (map.latLngToLayerPoint(e.marker.getLatLng()).distanceTo(map.latLngToLayerPoint(to)) >= 1)
        { e.marker.setLatLng(to); glideMoved++; }
    }
    glideMs = performance.now() - t0;
  }

  // ------------------------------------------------------------ look: map / radar scope
  const blackScope = () => isRadar() && disp.background === "black";
  const COAST_CREDIT = 'Coastlines: <a href="https://www.naturalearthdata.com/">Natural Earth</a>';

  function setStyle(cfg) {
    Object.assign(disp, cfg || {});
    const radar = isRadar(), black = blackScope(), cl = document.body.classList;
    cl.toggle("radar", radar);
    cl.toggle("bg-black", black);
    cl.toggle("bg-dark", radar && !black);
    cl.toggle("round", !!disp.round);
    // Settings → Display → Details panel: a bottom bar instead of the side panel (round has its band)
    cl.toggle("bar", !disp.round && (disp.details === "bar" || disp.details === "float"));
    cl.toggle("bar-float", !disp.round && disp.details === "float");
    // Settings → Display → Animations; the system's "reduce motion" too, where the page can see it
    cl.toggle("motion", disp.motion !== false && !matchMedia("(prefers-reduced-motion: reduce)").matches);
    if (!map) return;
    // Black scope: no tile layer at all, so no tile requests either.
    if (black && map.hasLayer(tiles)) map.removeLayer(tiles);
    if (!black && !map.hasLayer(tiles)) tiles.addTo(map);
    map.attributionControl.removeAttribution(COAST_CREDIT);
    if (black) { map.attributionControl.addAttribution(COAST_CREDIT); Scope.loadCoast(); }
    for (const e of store.values()) {
      render(e);
      e.el.classList.toggle("stale", Date.now() - e.lastSeen > staleMs());
    }
    if (selected) { drawTrail(); drawRoute(); $("alt-legend").hidden = radar; }
    if (disp.smooth && !glideFrame) glideFrame = requestAnimationFrame(glide);
    if (!disp.smooth && glideFrame) {  // off: every aircraft back on its reported position
      cancelAnimationFrame(glideFrame);
      glideFrame = null;
      for (const e of store.values()) e.marker.setLatLng([e.d.lat, e.d.lon]);
    }
    if (owLayer) setOverwatch({});  // recolour the pin
    Scope.redraw();
  }

  // One canvas below the trail/route lines: radar history dots, range rings, coastlines.
  // Like Leaflet's own renderers it is drawn with a margin around the view and moves with the
  // map while dragging; it is redrawn (coalesced per frame) when a move ends or data arrives.
  // Redrawing on every pan frame cost ~50 ms per frame with 2,000 aircraft (software GL).
  const Scope = (() => {
    const PAD = 0.15;  // margin around the view, as a fraction of its size
    let canvas = null, ctx = null, queued = false, coast = null, loading = false, lastMs = 0;

    function init() {
      const pane = map.createPane("scope");
      pane.style.zIndex = 350;  // above tiles (200), below overlays (400) and markers (600)
      pane.style.pointerEvents = "none";
      canvas = L.DomUtil.create("canvas", "leaflet-zoom-hide", pane);
      ctx = canvas.getContext("2d");
      map.on("moveend zoomend resize viewreset", redraw);
      if (document.fonts) document.fonts.ready.then(redraw);  // canvas labels use the web font
    }

    function loadCoast() {
      if (coast || loading) return;
      if (window.SQUAWK_COAST) return prepCoast();
      loading = true;
      const s = document.createElement("script");
      s.src = "data/coast.js";
      s.onload = () => { loading = false; prepCoast(); redraw(); };
      s.onerror = () => { loading = false; };
      document.head.appendChild(s);
    }

    function prepCoast() {
      const c = window.SQUAWK_COAST;
      const prep = (lines) => lines.map((pts) => {
        let w = 180, e = -180, s = 90, n = -90;
        for (let i = 0; i < pts.length; i += 2) {
          w = Math.min(w, pts[i]); e = Math.max(e, pts[i]);
          s = Math.min(s, pts[i + 1]); n = Math.max(n, pts[i + 1]);
        }
        return {pts, w, e, s, n};
      });
      coast = {coast: prep(c.coast), borders: prep(c.borders)};
    }

    function redraw() {
      if (!canvas || queued) return;
      queued = true;
      requestAnimationFrame(() => { queued = false; const t = performance.now(); draw(); lastMs = performance.now() - t; });
    }

    function draw() {
      const view = map.getSize(), pad = view.multiplyBy(PAD).round();
      const size = view.add(pad.multiplyBy(2)), dpr = window.devicePixelRatio || 1;
      if (canvas.width !== size.x * dpr || canvas.height !== size.y * dpr) {
        canvas.width = size.x * dpr; canvas.height = size.y * dpr;
        canvas.style.width = `${size.x}px`; canvas.style.height = `${size.y}px`;
      }
      L.DomUtil.setPosition(canvas, map.containerPointToLayerPoint(pad.multiplyBy(-1)));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      ctx.clearRect(0, 0, size.x, size.y);
      if (!isRadar()) return;
      const z = map.getZoom(), world = 256 * 2 ** z, origin = map.getPixelBounds().min.subtract(pad);
      const b = L.latLngBounds(map.containerPointToLatLng(pad.multiplyBy(-1)),
                               map.containerPointToLatLng(view.add(pad))), cLon = map.getCenter().lng;
      const px = (lon) => world * (lon + 180) / 360 - origin.x;
      const py = (lat) => {
        const s = Math.sin(rad(Math.max(-85.05, Math.min(85.05, lat))));
        return world * (0.5 - Math.log((1 + s) / (1 - s)) / (4 * Math.PI)) - origin.y;
      };
      if (coast && blackScope()) drawCoast(b, px, py);
      if (disp.rings) drawRings(view, pad, z, px, py, b);
      else centre = null;
      drawDots(px, py, cLon);
    }

    function drawCoast(b, px, py) {
      const W = b.getWest(), E = b.getEast(), S = b.getSouth(), N = b.getNorth();
      const pass = (lines, style, width) => {
        ctx.strokeStyle = style; ctx.lineWidth = width;
        ctx.beginPath();
        for (const l of lines) {
          if (l.n < S || l.s > N) continue;
          for (const k of [-360, 0, 360]) {  // world copies next to the date line
            if (l.e + k < W || l.w + k > E) continue;
            const p = l.pts;
            ctx.moveTo(px(p[0] + k), py(p[1]));
            for (let i = 2; i < p.length; i += 2) ctx.lineTo(px(p[i] + k), py(p[i + 1]));
          }
        }
        ctx.stroke();
      };
      pass(coast.borders, "rgba(120, 150, 130, .35)", 1);
      pass(coast.coast, "rgba(140, 190, 160, .55)", 1.1);
    }

    // Range rings around the nearest area control centre (web/data/acc.js): true distance
    // circles, 30° bearing lines, bearing labels where the lines leave the view.
    const ACC_MAX_NM = 800;  // farther than this from the view centre: no rings
    let centre = null;       // {name, lat, lon, nm} of the last draw, for tests and the legend

    function bearing(a, b) {
      const p1 = rad(a.lat), p2 = rad(b.lat), dl = rad(b.lon - a.lon);
      return (deg(Math.atan2(Math.sin(dl) * Math.cos(p2),
                             Math.cos(p1) * Math.sin(p2) - Math.sin(p1) * Math.cos(p2) * Math.cos(dl))) + 360) % 360;
    }

    // Where the polyline pts (canvas px) leaves the rectangle r = [x0, y0, x1, y1], or null.
    function exitPoint(pts, r) {
      const inside = ([x, y]) => x >= r[0] && x <= r[2] && y >= r[1] && y <= r[3];
      for (let i = pts.length - 1; i > 0; i--) {
        const a = pts[i - 1], b = pts[i];
        if (!inside(a) || inside(b)) continue;
        let lo = 0, hi = 1;  // bisect the crossing
        for (let k = 0; k < 20; k++) {
          const m = (lo + hi) / 2;
          if (inside([a[0] + (b[0] - a[0]) * m, a[1] + (b[1] - a[1]) * m])) lo = m; else hi = m;
        }
        return [a[0] + (b[0] - a[0]) * lo, a[1] + (b[1] - a[1]) * lo];
      }
      return null;
    }

    function drawRings(view, pad, z, px, py, b) {
      const c = map.getCenter(), cLon = ((c.lng + 540) % 360) - 180;
      const acc = nearestAcc({lat: c.lat, lon: cLon}, ACC_MAX_NM);
      centre = acc;
      ctx.font = "10px 'JetBrains Mono', monospace";
      ctx.fillStyle = "rgba(120, 220, 150, .6)";
      const legendY = pad.y + view.y - 8;
      if (!acc) {
        ctx.fillText(`no control centre within ${ACC_MAX_NM} nm`, pad.x + 8, legendY);
        return;
      }
      const shift = c.lng - cLon;  // world copy the map currently shows
      const P = ([lat, lon]) => {
        let l = lon + shift;
        while (l - acc.lon - shift > 180) l -= 360;
        while (acc.lon + shift - l > 180) l += 360;
        return [px(l), py(lat)];
      };
      const ppn = pxPerNm(c.lat);
      let step = 1;
      for (const s of [1, 2, 5, 10, 20, 50, 100, 200, 500]) { step = s; if (s * ppn >= 70) break; }
      const corners = [b.getNorthWest(), b.getNorthEast(), b.getSouthWest(), b.getSouthEast()];
      const far = Math.max(...corners.map((k) => distNm(acc, {lat: k.lat, lon: k.lng - shift})));
      const rings = Math.min(60, Math.ceil(far / step));
      const maxNm = rings * step;
      const near = Math.max(0, acc.nm - Math.hypot(view.x, view.y) / ppn);  // nm to the view

      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(120, 220, 150, .22)";
      ctx.beginPath();
      for (let n = 1; n <= rings; n++) {
        if (n * step < near) continue;  // ring entirely outside the view
        for (let a = 0; a <= 360; a += 4) {
          const [x, y] = P(destination(acc.lat, acc.lon, a, n * step));
          a ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
        }
      }
      const spokes = [];
      for (let a = 0; a < 360; a += 30) {
        const pts = [];
        for (let k = 0; k <= 24; k++) pts.push(P(destination(acc.lat, acc.lon, a, Math.max(.5, maxNm * k / 24))));
        spokes.push([a, pts]);
        ctx.moveTo(...pts[0]);
        for (const q of pts.slice(1)) ctx.lineTo(...q);
      }
      ctx.stroke();

      // labels: ring distances along the line towards the view centre, bearings at the edge
      const [ax, ay] = P([acc.lat, acc.lon]);
      const rect = [pad.x + 16, pad.y + 12, pad.x + view.x - 16, pad.y + view.y - 22];
      const inView = ax >= rect[0] && ax <= rect[2] && ay >= rect[1] && ay <= rect[3];
      const lblBrg = inView ? 45 : bearing(acc, {lat: c.lat, lon: cLon});
      for (let n = 1; n <= rings; n++) {
        const [x, y] = P(destination(acc.lat, acc.lon, lblBrg, n * step));
        ctx.fillText(`${n * step}`, x + 3, y - 3);
      }
      ctx.textAlign = "center"; ctx.textBaseline = "middle";
      for (const [a, pts] of spokes) {
        const q = exitPoint(pts, rect);
        if (q) ctx.fillText(String(a).padStart(3, "0"), q[0], q[1]);
      }
      ctx.textAlign = "start"; ctx.textBaseline = "alphabetic";
      // the centre itself: a small diamond with its name
      ctx.strokeStyle = "rgba(150, 240, 175, .9)";
      ctx.beginPath();
      ctx.moveTo(ax, ay - 6); ctx.lineTo(ax + 6, ay); ctx.lineTo(ax, ay + 6); ctx.lineTo(ax - 6, ay); ctx.closePath();
      ctx.stroke();
      ctx.fillStyle = "rgba(150, 240, 175, .9)";
      ctx.fillText(acc.name, ax + 9, ay + 4);
      ctx.fillStyle = "rgba(120, 220, 150, .6)";
      ctx.fillText(`${acc.name} · rings every ${step} nm · ${Math.round(acc.nm)} nm from view centre`,
                   pad.x + 8, legendY);
    }

    function drawDots(px, py, cLon) {
      const now = Date.now();
      for (let k = 1; k <= DOTS; k++) {  // one fill per age step: few state changes
        ctx.fillStyle = `rgba(110, 255, 150, ${(0.75 * (1 - (k - 1) / DOTS)).toFixed(2)})`;
        ctx.beginPath();
        for (const e of store.values()) {
          const t = e.trail, i = t.length - 1 - k;
          if (i < 0 || now - e.lastSeen > staleMs()) continue;
          let lon = t[i][1];
          while (lon - cLon > 180) lon -= 360;
          while (cLon - lon > 180) lon += 360;
          ctx.rect(px(lon) - 1.25, py(t[i][0]) - 1.25, 2.5, 2.5);
        }
        ctx.fill();
      }
    }

    return {init, redraw, loadCoast, loaded: () => !!coast, canvas: () => canvas,
            lastMs: () => lastMs, centre: () => centre};
  })();

  // ------------------------------------------------------------ QWebChannel
  if (typeof QWebChannel !== "undefined" && typeof qt !== "undefined") {
    new QWebChannel(qt.webChannelTransport, (ch) => {
      bridge = ch.objects.bridge;
      bridge.ready();
    });
  } else {
    // Opened in a plain browser: run standalone for layout work.
    window.addEventListener("load", () => init({center: [50.04, 8.56], zoom: 8, version: "dev"}));
  }

  // _debug is for automated tests only (tests/ and manual profiling).
  return {init, update, focus, select, deselect, setError, toast, stats, setHistory, setRoute, setPhoto,
          setStyle, setOverwatch,
          _debug: () => ({map, store, trailLayer, trailCount, routeLayer, tiles, disp, Scope, squawkInfo, ow, owLayer,
                   glide: {ms: glideMs, moved: glideMoved}})};
})();
