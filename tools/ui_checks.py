# SPDX-License-Identifier: GPL-3.0-only
"""Scripted end-to-end UI checks against the real app (offscreen).

Usage (from the repo root):
  QT_QPA_PLATFORM=offscreen PYTHONPATH=. python tools/ui_checks.py MODE [SOURCE] SCREENSHOT_DIR
MODE: interaction | outage (~100 s) | perf (2,000 aircraft) | security | live SOURCE (real network)
Use a throwaway XDG_CONFIG_HOME/XDG_DATA_HOME to keep your own settings untouched.
"""
import json
import sys
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QApplication

from squawk.webscheme import register_scheme  # noqa: E402

QApplication.setAttribute(Qt.AA_ShareOpenGLContexts)
register_scheme()  # the page is served from squawk://app/
app = QApplication(sys.argv[:1])
from PySide6.QtTest import QTest  # noqa: E402

from squawk.app import MainWindow, parse_args  # noqa: E402

mode = sys.argv[1]
SHOTS = sys.argv[-1]
T0 = time.monotonic()
results = {}
fails = []


def log(*a):
    print(f"[{time.monotonic() - T0:5.1f}s]", *a, flush=True)


def check(name, cond, info=""):
    results[name] = bool(cond)
    log(("PASS" if cond else "FAIL"), name, info)
    if not cond:
        fails.append(name)


args = {"interaction": ["--mock"], "outage": ["--mock", "--mock-outage", "8:45"],
        "perf": ["--mock", "--mock-count", "2000"], "security": ["--mock"], "live": []}[mode]
w = MainWindow(parse_args(args))
w.resize(1280, 800)
w.show()


def js(code, cb):
    w.page.runJavaScript(f"JSON.stringify((() => {{ {code} }})())", 0,
                         lambda r: cb(json.loads(r) if r else None))


steps = []


def at(t, fn):
    steps.append((t, fn))


def shot(name):
    w.grab().save(f"{SHOTS}/{name}.png")


STATE_JS = """
  const d = App._debug(); const st = d.store;
  let stale = 0; for (const e of st.values()) if (e.el.classList.contains('stale')) stale++;
  const n = document.getElementById('notice'), p = document.getElementById('panel'),
        t = document.getElementById('toast');
  return {count: st.size, stale, sel: App.stats().selected,
          panel: !p.hidden, callsign: document.getElementById('p-callsign').textContent,
          rows: document.querySelectorAll('#p-fields tr').length,
          trail: d.trailLine.getLatLngs().length,
          notice: n.hidden ? null : n.textContent, toast: t.hidden ? null : t.textContent,
          zoom: d.map.getZoom()};
"""


def state(cb):
    js(STATE_JS, cb)


# ------------------------------------------------------------------ interaction
if mode == "interaction":
    ctx = {}

    def pick():
        # prefer an aircraft that has a (mock) route, so the route display gets checked too
        from squawk.sources.routes import MockRoutes
        mr = MockRoutes()
        routed = [h for h, a in w.known.items() if mr.fetch(a.get("callsign") or "")]
        js(f"""const d = App._debug(); const b = d.map.getBounds(); const routed = new Set({json.dumps(routed)});
              for (const [h, e] of d.store) if (!e.d.on_ground && !e.d.emergency && e.d.callsign
                  && routed.has(h) && b.contains([e.d.lat, e.d.lon])) {{ e.marker.fire('click'); return h; }}
              return null;""", lambda h: (ctx.update(hex=h), log("clicked marker", h)))
    at(5, pick)
    at(6, lambda: state(lambda s: (
        check("marker click selects", s["sel"] == ctx["hex"], s),
        check("details panel shown with fields", s["panel"] and s["rows"] >= 10, f"rows={s['rows']}"),
        ctx.update(trail0=s["trail"]), shot("1-selected"))))
    at(8, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr'))
                           r[tr.cells[0].textContent] = tr.cells[1].textContent;
                         return {fp: r['Flight path'], trail: App._debug().trailLine.getLatLngs().length};""",
                     lambda r: (check("history loaded on select", r["trail"] >= 80 and
                                      r["fp"].startswith("since"), r),
                                ctx.update(trail0=r["trail"]), shot("1b-history"))))
    at(8.5, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr'))
                             r[tr.cells[0].textContent] = tr.cells[1].textContent;
                           const box = document.getElementById('p-route');
                           return {from: r['From'], to: r['To'], airline: r['Airline'], header: !box.hidden,
                                   codes: box.querySelector('.codes').textContent,
                                   layers: App._debug().routeLayer.getLayers().length};""",
                       lambda r: (check("route shown on select (header, rows, map line)",
                                        r["header"] and "→" in r["codes"] and r["from"] and r["to"]
                                        and r["layers"] >= 3, r), shot("1c-route"))))
    at(18, lambda: state(lambda s: check("trail grows over polls", s["trail"] > ctx["trail0"],
                                         f"{ctx['trail0']} -> {s['trail']}")))
    at(18.5, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr'))
                              r[tr.cells[0].textContent] = tr.cells[1].textContent; return r;""",
                        lambda r: (log("panel fields:", r),
                                   check("dual units", " ft · " in r.get("Altitude", "") and
                                         " kt · " in r.get("Ground speed", ""), r.get("Altitude")))))

    def esc():
        w.webview.setFocus()
        QTest.keyClick(w.webview.focusProxy() or w.webview, Qt.Key_Escape)
    at(19, esc)
    at(20, lambda: state(lambda s: check("Esc deselects", s["sel"] is None and not s["panel"], s)))
    at(20.2, lambda: js("return App._debug().routeLayer.getLayers().length",
                        lambda n: check("deselect removes route line", n == 0, n)))
    at(21, lambda: w.search("mayday1"))
    at(24, lambda: state(lambda s: (
        check("search selects + pans to MAYDAY1", s["panel"] and s["callsign"] == "MAYDAY1", s),
        shot("2-search-emergency"))))
    at(25, lambda: js("App._debug().map.fire('click'); return 1", lambda _: None))
    at(26, lambda: state(lambda s: check("empty-map click deselects", s["sel"] is None, s)))
    at(27, lambda: w.search("ZZZ9999"))
    at(30, lambda: state(lambda s: check("not found -> toast", s["toast"] and
                                         "Not currently tracked" in s["toast"], s["toast"])))
    at(30.5, lambda: check("status bar text", "aircraft · Mock" in w.status_label.text(),
                           w.status_label.text()))
    at(31, lambda: js("App._debug().map.setZoom(5); return 1", lambda _: None))
    at(33, lambda: state(lambda s: (check("zoomed-out notice", s["notice"] and "250 nm" in s["notice"],
                                          s["notice"]), shot("3-zoomed-out"))))
    at(34, lambda: check("view radius capped at 250", w.view["radius_nm"] <= 250 and w.view["capped"],
                         w.view))
    END = 35

# ------------------------------------------------------------------ outage (8 s .. 45 s)
elif mode == "outage":
    ctx = {}
    at(6, lambda: state(lambda s: (ctx.update(c0=s["count"]), log("before outage", s))))
    at(14, lambda: (check("error in status bar", "⚠" in w.status_label.text(), w.status_label.text()),
                    state(lambda s: (check("error notice on map", s["notice"] and "⚠" in s["notice"],
                                           s["notice"]),
                                     check("data kept during outage", s["count"] == ctx["c0"],
                                           f"{s['count']} vs {ctx['c0']}")))))
    at(42, lambda: state(lambda s: (check("stale aircraft greyed after 30 s",
                                          s["stale"] == s["count"] > 0, s),
                                    check("nothing pruned during outage", s["count"] == ctx["c0"]),
                                    shot("4-outage-stale"))))
    at(43, lambda: log("status:", w.status_label.text(), "backoff delay", w.backoff.delay))
    ctx_recover = {}

    def poll_recover():
        if w.error is None and w.last_update and time.monotonic() - T0 > 45:
            ctx_recover.setdefault("t", time.monotonic() - T0)
    rec = QTimer(interval=500, timeout=poll_recover)
    rec.start()
    at(100, lambda: state(lambda s: (
        check("recovers without restart", w.error is None and s["stale"] == 0 and s["notice"] is None,
              f"recovered at {ctx_recover.get('t')} s; {s}"),
        shot("5-recovered"))))
    END = 101

# ------------------------------------------------------------------ perf (2000 aircraft)
elif mode == "perf":
    at(1, lambda: None)
    at(3, lambda: js("App._debug().map.setView([50.04, 8.56], 6); return 1", lambda _: None))
    at(12, lambda: state(lambda s: (log("perf state", s), check("~2000 aircraft loaded",
                                                                  s["count"] > 1800, s["count"]),
                                    shot("6-2000-aircraft"))))
    PAN_JS = """
      const m = App._debug().map; window.__frames = []; let last = performance.now(), i = 0;
      function f(now) { window.__frames.push(now - last); last = now;
        if (i++ < 120) { m.panBy([i % 40 < 20 ? 25 : -25, 8], {animate: false}); requestAnimationFrame(f); } }
      requestAnimationFrame(f); return 1;"""
    at(13, lambda: js(PAN_JS, lambda _: None))
    at(22, lambda: js("""const f = window.__frames.slice(1); f.sort((a,b)=>a-b);
                         return {n: f.length, max: f[f.length-1], p95: f[Math.floor(f.length*.95)],
                                 median: f[f.length>>1]};""",
                      lambda r: (log("pan frame times (ms)", r),
                                 check("no frame > 200 ms while panning", r and r["max"] < 200, r))))
    UPD_JS = """
      const st = App._debug().store; const ac = [...st.values()].map(e => Object.assign({}, e.d,
          {lat: e.d.lat + 0.01, track_deg: (e.d.track_deg || 0) + 7, alt_ft: (e.d.alt_ft || 0) + 900}));
      const t = performance.now(); App.update({aircraft: ac, source: 'x', merge: true});
      return {n: ac.length, ms: performance.now() - t};"""
    at(23, lambda: js(UPD_JS, lambda r: (log("App.update", r),
                                         check("update of all markers < 200 ms", r["ms"] < 200, r))))
    END = 25

# ------------------------------------------------------------------ live source
elif mode == "live":
    src = sys.argv[2]
    ctx = {}

    def setup():
        w.source_box.setCurrentIndex(w.source_box.findData(src))
        js("App._debug().map.setView([50.04, 8.56], 8); return 1", lambda _: None)
    at(3, setup)
    at(4, lambda: (ctx.update(t=time.monotonic(), starts=[]),))

    def track():
        if "starts" in ctx and (not ctx["starts"] or ctx["starts"][-1] != w.last_start) \
                and w.last_start > 0:
            ctx["starts"].append(w.last_start)
    tr = QTimer(interval=100, timeout=track)
    tr.start()
    at(14, lambda: (log("view radius nm:", round(w.view["radius_nm"])),
                    state(lambda s: check(f"{src}: aircraft within 10 s", s["count"] > 0,
                                          f"count={s['count']} status={w.status_label.text()}"))))
    at(15, lambda: js("""const d = App._debug(); const b = d.map.getBounds();
              for (const [h, e] of d.store) if (!e.d.on_ground && b.contains([e.d.lat, e.d.lon])
                  && /^[0-9a-f]{6}$/.test(h)) { e.marker.fire('click'); return h; } return null;""",
                      lambda h: log("selected", h)))
    at(16, lambda: js("App._debug().map.panBy([400, 0], {animate: false}); return 1", lambda _: None))
    at(23, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr'))
                           r[tr.cells[0].textContent] = tr.cells[1].textContent;
                         return {fp: r['Flight path'], trail: App._debug().trailLine.getLatLngs().length};""",
                      lambda r: check(f"{src}: flight history", r and (r["fp"] or "").startswith("since"), r)))
    at(24, lambda: (
        log("fetch start times:", [round(x - T0, 1) for x in ctx["starts"]]),
        check(f"{src}: spacing >= min_interval/min_spacing",
              all(b - a >= w.source.min_spacing - 0.05 for a, b in zip(ctx["starts"], ctx["starts"][1:]))),
        check(f"{src}: pan triggered extra fetch", len(ctx["starts"]) >= 3, len(ctx["starts"])),
        check(f"{src}: no error", w.error is None, w.error),
        shot(f"live-{src}")))
    END = 25


# ------------------------------------------------------------------ security (attacks the page)
if mode == "security":
    from PySide6.QtWebEngineCore import QWebEngineSettings as WS
    XSS = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=2</script>'
    EVIL = {"hex": "abcdef", "callsign": XSS, "reg": XSS, "type": XSS, "desc": XSS, "operator": XSS,
            "lat": 50.1, "lon": 8.6, "alt_ft": 30000, "on_ground": False, "gs_kt": 400.0,
            "track_deg": 90.0, "vrate_fpm": 0, "squawk": "1234", "emergency": False,
            "military": False, "category": XSS, "seen_s": 0.0, "source": XSS}
    AP = {"icao": XSS, "iata": XSS, "name": XSS, "city": XSS, "country": XSS, "lat": 50.0, "lon": 8.5}
    ROUTE = {"route": {"callsign": XSS, "callsign_iata": XSS, "airline": {"name": XSS},
                       "origin": AP, "midpoint": AP, "destination": dict(AP, lat=52.0, lon=13.0)},
             "error": None, "plausible": True, "source": XSS}

    at(4, lambda: (
        check("page served from squawk://app/", w.page.url().toString() == "squawk://app/index.html",
              w.page.url().toString()),
        check("file:// access switched off",
              not w.page.settings().testAttribute(WS.WebAttribute.LocalContentCanAccessFileUrls))))
    at(4.5, lambda: js("""let r = {};
        try { const x = new XMLHttpRequest(); x.open('GET', 'file:///etc/hostname', false); x.send();
              r.file = x.responseText.length; } catch (e) { r.file = 'blocked'; }
        try { r.eval = eval('1 + 1'); } catch (e) { r.eval = 'blocked'; }
        r.cookie = document.cookie;
        try { localStorage.setItem('x', '1'); r.storage = 'available'; } catch (e) { r.storage = 'blocked'; }
        document.body.insertAdjacentHTML('beforeend', '<img id="csp-probe" src="x" onerror="window.__csp = 1">');
        return r;""", lambda r: (
        check("page cannot read local files", r["file"] == "blocked", r),
        check("CSP blocks eval", r["eval"] == "blocked", r),
        check("no cookies", r["cookie"] == "", r),
        check("local storage off", r["storage"] == "blocked", r))))
    at(5.5, lambda: js("return {csp: window.__csp || null}",
                       lambda r: check("CSP blocks inline event handlers", r["csp"] is None, r)))
    # escaping: feed raw hostile text past the parsers straight into the page
    at(6, lambda: js(f"""App.update({{aircraft: [{json.dumps(EVIL)}], source: "x", merge: true}});
                        App.select("abcdef"); App.setRoute("abcdef", {json.dumps(ROUTE)}); return 1""",
                     lambda _: None))
    at(7, lambda: js("""const p = document.getElementById('panel');
        return {imgs: p.querySelectorAll('img').length, scripts: p.querySelectorAll('script').length,
                pwned: window.__pwned || null, shown: p.textContent.includes('<img src=x'),
                tooltips: [...document.querySelectorAll('.leaflet-tooltip img, .leaflet-tooltip script')].length};""",
                     lambda r: (check("hostile API text is shown as text, never as HTML",
                                      r["imgs"] == 0 and r["scripts"] == 0 and r["tooltips"] == 0
                                      and r["pwned"] is None and r["shown"], r), shot("sec-xss"))))
    at(8, lambda: js("location.href = 'https://example.com/'; return 1", lambda _: None))
    at(9.5, lambda: check("page cannot navigate away",
                          w.page.url().toString() == "squawk://app/index.html", w.page.url().toString()))

    def drop_expected_errors():
        # the probes above are *meant* to trigger CSP / access errors; keep anything else
        bad = ("Content Security Policy", "csp-probe", "file:///etc/hostname", "Not allowed to load",
               "NetworkError", "Refused", "unsafe-eval", "Access to storage", "localStorage")
        before = list(w.page.js_errors)
        w.page.js_errors[:] = [e for e in before if not any(b in e for b in bad)]
        log("expected (probe) errors dropped:", len(before) - len(w.page.js_errors))
    at(10, drop_expected_errors)
    END = 10.5


def run():
    t = time.monotonic() - T0
    while steps and steps[0][0] <= t:
        _, fn = steps.pop(0)
        try:
            fn()
        except Exception as e:  # report and continue
            log("STEP ERROR", repr(e))
            fails.append(repr(e))
    if t > END + 2:
        log("JS errors:", w.page.js_errors)
        print("RESULT", json.dumps({"fails": fails, "js_errors": w.page.js_errors}), flush=True)
        app.exit(1 if (fails or w.page.js_errors) else 0)


steps.sort(key=lambda s: s[0])
timer = QTimer(interval=100, timeout=run)
timer.start()
sys.exit(app.exec())
