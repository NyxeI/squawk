// SPDX-License-Identifier: GPL-3.0-only
// Squawk map front-end. Python calls App.* via runJavaScript; JS calls Python via the
// QWebChannel object `bridge`.
"use strict";

const App = (() => {
  const MAX_RADIUS_NM = 250;
  const PRUNE_AFTER_MS = 60_000;  // relative to the last successful update
  const STALE_AFTER_MS = 30_000;  // wall clock: grey out
  const TRAIL_MAX = 500;
  const NM = 1852;

  let map = null, bridge = null, layer = null, trailLine = null, routeLayer = null;
  let selected = null, lastSuccess = 0, debounce = null;
  const store = new Map();  // hex -> {d, marker, rot, el, shape, color, trail, lastSeen}

  // ------------------------------------------------------------ helpers
  const $ = (id) => document.getElementById(id);
  const fmt = (n, d = 0) => n.toLocaleString("en-US", {maximumFractionDigits: d, minimumFractionDigits: d});
  const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

  function shapeFor(d) {
    const c = d.category || "";
    if (c === "C1" || c === "C2") return "ground";
    if (c === "A7") return "heli";
    if (c === "A5" || c === "A4") return "heavy";
    if (c === "A1" || c === "A2" || c === "B1" || c === "B4") return "light";
    return "jet";
  }
  const SIZES = {heavy: 30, jet: 24, light: 21, heli: 24, ground: 12};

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
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);
    map.attributionControl.setPrefix(`Squawk ${esc(cfg.version)} · Leaflet`);
    layer = L.layerGroup().addTo(map);
    trailLine = L.polyline([], {color: "#d6336c", weight: 2.5, opacity: .85, interactive: false}).addTo(map);
    routeLayer = L.layerGroup().addTo(map);

    map.on("moveend", () => { clearTimeout(debounce); debounce = setTimeout(sendView, 500); });
    const zoomClass = () => {
      const z = map.getZoom(), c = map.getContainer().classList;
      c.toggle("z-far", z <= 6);
      c.toggle("z-mid", z === 7);
    };
    map.on("zoomend", zoomClass);
    zoomClass();
    map.on("click", () => deselect());
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") deselect(); });
    $("panel-close").addEventListener("click", () => deselect());
    $("panel-toggle").addEventListener("click", () => {
      const p = $("panel");
      p.classList.toggle("collapsed");
      $("panel-toggle").textContent = p.classList.contains("collapsed") ? "‹" : "›";
    });
    setInterval(tick, 1000);
    sendView();
  }

  function sendView() {
    const b = map.getBounds(), c = map.getCenter();
    const radius = map.distance(b.getSouthWest(), b.getNorthEast()) / 2 / NM;
    const capped = radius > MAX_RADIUS_NM;
    const clampLon = (x) => Math.max(-180, Math.min(180, x));
    const lon = ((c.lng + 540) % 360) - 180;  // wrap after worldCopyJump
    const v = {lat: c.lat, lon, zoom: map.getZoom(), radius_nm: Math.min(radius, MAX_RADIUS_NM), capped,
               bbox: [b.getSouth(), clampLon(b.getWest()), b.getNorth(), clampLon(b.getEast())]};
    const n = $("notice");
    if (capped) { n.textContent = "Zoomed out — showing 250 nm around center"; n.hidden = false; n.classList.remove("error"); }
    else if (!n.classList.contains("error")) n.hidden = true;
    if (bridge) bridge.onViewChanged(JSON.stringify(v));
  }

  // ------------------------------------------------------------ data updates
  function makeIcon(shape) {
    const s = SIZES[shape];
    return L.divIcon({className: "ac", iconSize: [s, s],
                      html: `<div class="rot"><svg><use href="#s-${shape}"/></svg></div>`});
  }

  function refreshRefs(e) {
    e.el = e.marker.getElement();
    e.rot = e.el.firstChild;
    e.svg = e.rot.firstChild;
    e.color = e.rotation = null;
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
    const color = altColor(d);
    if (color !== e.color) { e.svg.style.color = color; e.color = color; }
    const rot = Math.round(d.track_deg ?? 0);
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
        e = {d, marker, shape: shapeFor(d), label: label(d), trail: [[d.lat, d.lon]], lastSeen: seen,
             since: seen / 1000, history: null};
        refreshRefs(e);
        store.set(d.hex, e);
      } else {
        if (seen < e.lastSeen) continue;  // older than what we have (e.g. other source)
        const last = e.trail[e.trail.length - 1];
        if (last[0] !== d.lat || last[1] !== d.lon) {
          e.trail.push([d.lat, d.lon]);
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
      setError(null);
      for (const [hex, e] of store) {
        if (lastSuccess - e.lastSeen > PRUNE_AFTER_MS) {
          layer.removeLayer(e.marker);
          store.delete(hex);
          if (hex === selected) deselect();
        }
      }
    }
    if (selected && store.has(selected)) { drawTrail(); showDetails(); }
    if (bridge) bridge.stats(store.size);
  }

  function tick() {
    const now = Date.now();
    for (const e of store.values()) {
      const stale = now - e.lastSeen > STALE_AFTER_MS;
      if (stale !== e.el.classList.contains("stale")) e.el.classList.toggle("stale", stale);
    }
    if (selected) showDetails();
  }

  // ------------------------------------------------------------ selection / details
  function select(hex) {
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
    showDetails();
    if (bridge) bridge.select(hex);
  }

  function deselect(silent) {
    if (!selected) return;
    const e = store.get(selected);
    if (e) { e.el.classList.remove("sel"); e.marker.setZIndexOffset(e.d.emergency ? 5000 : 0); }
    selected = null;
    trailLine.setLatLngs([]);
    routeLayer.clearLayers();
    $("panel").hidden = true;
    if (bridge && !silent) bridge.select("");
  }

  // ------------------------------------------------------------ trail + flight history
  // history = positions of the current flight from before this session saw the aircraft,
  // fetched by Python when an aircraft is selected: {state, pts: [[lat, lon]], start, error}
  function setHistory(hex, h) {
    const e = store.get(hex);
    if (!e) return;
    if (h.loading) e.history = {state: "loading"};
    else if (h.error) e.history = {state: "error", error: h.error};
    else {
      // keep only what happened before our own trail starts; thin out very long flights
      let pts = h.points.filter((p) => p[0] < e.since - 1);
      const step = Math.ceil(pts.length / 4000);
      if (step > 1) pts = pts.filter((_, i) => i % step === 0 || i === pts.length - 1);
      e.history = {state: "ok", pts: pts.map((p) => [p[1], p[2]]),
                   start: h.points.length ? h.points[0][0] : null};
    }
    if (hex === selected) { drawTrail(); showDetails(); }
  }

  function drawTrail() {
    const e = store.get(selected);
    if (!e) return;
    const hist = e.history && e.history.state === "ok" ? e.history.pts : [];
    trailLine.setLatLngs(hist.length ? hist.concat(e.trail) : e.trail);
  }

  function historyText(e) {
    const h = e.history;
    if (!h || h.state === "loading") return "loading…";
    if (h.state === "error") return `not available (${h.error})`;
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
    const color = e.route.plausible ? "#3b5bdb" : "#c77c02";
    for (let i = 0; i < stops.length - 1; i++) {
      L.polyline(greatCircle(stops[i], stops[i + 1]), {color, weight: 2, opacity: .7,
                 dashArray: "6 6", interactive: false}).addTo(routeLayer);
    }
    for (const a of stops) {
      L.circleMarker([a.lat, a.lon], {radius: 5, color, weight: 2, fillColor: "#fff", fillOpacity: 1})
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

  function focus(hex) {
    const e = store.get(hex);
    if (!e) return;
    map.setView([e.d.lat, e.d.lon], Math.max(map.getZoom(), 9));
    select(hex);
  }

  const SQUAWK_NAMES = {"7500": "hijack", "7600": "radio failure", "7700": "emergency"};
  const COMPASS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];

  function showDetails() {
    const e = store.get(selected);
    if (!e) return;
    const d = e.d;
    $("p-callsign").textContent = d.callsign || d.hex.toUpperCase();
    $("p-sub").textContent = [d.reg, d.type].filter(Boolean).join(" · ") || "Unknown aircraft";
    const age = Math.max(0, (Date.now() - e.lastSeen) / 1000);
    const badges = [];
    if (d.emergency) badges.push(`<span class="emerg">${(SQUAWK_NAMES[d.squawk] || "emergency").toUpperCase()}</span>`);
    if (d.military) badges.push('<span class="mil">MILITARY</span>');
    if (d.on_ground) badges.push('<span class="gnd">ON GROUND</span>');
    if (age > STALE_AFTER_MS / 1000) badges.push('<span class="stale">STALE</span>');
    if (e.route && e.route.state === "ok" && !e.route.plausible)
      badges.push('<span class="unconf" title="The aircraft is far from this route">ROUTE UNCONFIRMED</span>');
    showRouteHeader(e);
    $("p-badges").innerHTML = badges.join("");

    const dash = "—";
    const alt = d.on_ground ? "Ground" : d.alt_ft == null ? dash : `${fmt(d.alt_ft)} ft · ${fmt(d.alt_ft * 0.3048)} m`;
    const gs = d.gs_kt == null ? dash : `${fmt(d.gs_kt)} kt · ${fmt(d.gs_kt * 1.852)} km/h`;
    const vr = d.vrate_fpm == null ? dash :
      `${d.vrate_fpm > 0 ? "↑ " : d.vrate_fpm < 0 ? "↓ " : ""}${fmt(Math.abs(d.vrate_fpm))} ft/min · ${fmt(Math.abs(d.vrate_fpm) * 0.00508, 1)} m/s`;
    const hdg = d.track_deg == null ? dash : `${fmt(d.track_deg)}° ${COMPASS[Math.round(d.track_deg / 45) % 8]}`;
    const sq = d.squawk ? d.squawk + (SQUAWK_NAMES[d.squawk] ? ` (${SQUAWK_NAMES[d.squawk]})` : "") : dash;
    const rows = [
      ["Callsign", d.callsign || dash],
      ["Registration", d.reg || dash],
      ["Type", [d.type, d.desc].filter(Boolean).join(" — ") || dash],
      ["Operator", d.operator],
      ...routeRows(e),
      ["Altitude", alt],
      ["Ground speed", gs],
      ["Vertical rate", vr],
      ["Track", hdg],
      ["Squawk", sq],
      ["Position", `${d.lat.toFixed(4)}, ${d.lon.toFixed(4)}`],
      ["Last seen", `${fmt(age)} s ago`],
      ["Flight path", historyText(e)],
      ["ICAO hex", d.hex.toUpperCase()],
      ["Source", d.source],
    ];
    $("p-fields").tBodies[0].innerHTML = rows.filter((r) => r[1] != null)
      .map(([k, v]) => `<tr><th>${k}</th><td>${esc(v)}</td></tr>`).join("");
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
      if (map) sendViewNoticeOnly();
    }
  }

  function sendViewNoticeOnly() {
    const b = map.getBounds();
    if (map.distance(b.getSouthWest(), b.getNorthEast()) / 2 / NM > MAX_RADIUS_NM) {
      $("notice").textContent = "Zoomed out — showing 250 nm around center";
      $("notice").hidden = false;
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
    return {count: store.size, selected, markers: layer ? layer.getLayers().length : 0};
  }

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
  return {init, update, focus, select, deselect, setError, toast, stats, setHistory, setRoute,
          _debug: () => ({map, store, trailLine, routeLayer})};
})();
