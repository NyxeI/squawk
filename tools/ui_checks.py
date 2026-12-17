# SPDX-License-Identifier: GPL-3.0-only
"""Scripted end-to-end UI checks against the real app (offscreen).

Usage (from the repo root):
  QT_QPA_PLATFORM=offscreen PYTHONPATH=. python tools/ui_checks.py MODE [SOURCE] SCREENSHOT_DIR
MODE: interaction | outage (~100 s) | perf (2,000 aircraft) | perf-radar | radar (radar look)
      | round (720×720 round screen, touch) | widget (desktop widget, passive pop-up)
      | security | live SOURCE (real network)
      | readme (no checks: saves the README screenshots, e.g. to docs/screenshots)
Keep your own settings and tile cache untouched with a throwaway profile:
  Linux and Windows: SQUAWK_PROFILE_DIR=DIR (settings, web profile and cache below DIR)
  Linux only:        XDG_CONFIG_HOME / XDG_DATA_HOME / XDG_CACHE_HOME (ignored on Windows)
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


# Windows consoles default to cp1252, which can't print e.g. the "↗" in the mock photo credit.
sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def log(*a):
    print(f"[{time.monotonic() - T0:5.1f}s]", *a, flush=True)


def check(name, cond, info=""):
    results[name] = bool(cond)
    log(("PASS" if cond else "FAIL"), name, info)
    if not cond:
        fails.append(name)


args = {"interaction": ["--mock"], "outage": ["--mock", "--mock-outage", "8:45"],
        "perf": ["--mock", "--mock-count", "2000"], "perf-radar": ["--mock", "--mock-count", "2000"],
        "radar": ["--mock"], "round": ["--mock"], "widget": ["--mock"], "security": ["--mock"], "live": [],
        "readme": ["--mock"]}[mode]
w = MainWindow(parse_args(args))
if mode == "interaction":
    w.settings.photo_source = "airport-data"  # --mock: simulated photos, no network
if mode == "round":
    w.settings.round_screen = True
    w._apply_display()
w.resize(*((720, 720) if mode == "round" else (1280, 800)))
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
          rows: document.querySelectorAll('#p-fields tr:not(.sec)').length,
          trail: d.trailCount,
          notice: n.hidden ? null : n.textContent, toast: t.hidden ? null : t.textContent,
          zoom: d.map.getZoom()};
"""


def state(cb):
    js(STATE_JS, cb)


def settle(ms):
    """Let Qt animations run, without running the next steps inside this one."""
    timer.stop()
    QTest.qWait(ms)
    timer.start()


def settings_check(side, tag):
    """Settings window at SIDE px (round screens: 480): every tab narrower than its scroll area,
    or controls end up under the scrollbar; labels level with their control."""
    from PySide6.QtWidgets import QFormLayout

    from squawk.dialog import SettingsDialog
    dlg = SettingsDialog(w.settings, w)
    dlg.resize(side, side)
    dlg.show()
    over, skew, motion = {}, {}, {}
    bar = dlg.tabs.tabBar()
    for i in range(dlg.tabs.count()):
        dlg.tabs.setCurrentIndex(i)
        app.processEvents()
        sc, name = dlg.tabs.widget(i), dlg.tabs.tabText(i)
        moving = sc.graphicsEffect() is not None
        settle(300)
        if i:  # the first tab is already current: nothing to animate
            motion[name] = (moving, sc.graphicsEffect() is None, sc.pos().x(), bar.line.geometry() == bar.target())
        if sc.widget().minimumSizeHint().width() > sc.viewport().width():
            over[name] = (sc.widget().minimumSizeHint().width(), sc.viewport().width())
        form = sc.widget().layout()
        for r in range(form.rowCount()):
            lab, fld = (form.itemAt(r, role) for role in (QFormLayout.LabelRole, QFormLayout.FieldRole))
            if lab and fld:
                lab, fld = lab.widget(), fld.widget()
                first = fld.layout().itemAt(0).widget() if fld.layout() else fld  # control above a note
                if first.layout():  # a grid: its first cell
                    first = first.layout().itemAt(0).widget()
                dy = abs(lab.geometry().center().y() - first.mapTo(sc.widget(), first.rect().center()).y())
                if dy > 1:
                    skew[lab.text()] = dy
        dlg.grab().save(f"{SHOTS}/settings-{tag}-{i}.png")
    check(f"settings {side} px: no tab wider than its scroll area, tab bar fits",
          not over and dlg.tabs.tabBar().sizeHint().width() <= dlg.tabs.width(), over)
    check(f"settings {side} px: row labels level with their control", not skew, skew)
    check(f"settings {side} px: a new tab fades and slides in, then settles under its underline",
          all(m == (True, True, 0, True) for m in motion.values()), motion)
    check(f"settings {side} px: shows the current settings",
          dlg.style.currentData() == w.settings.style and dlg.round.isChecked() == w.settings.round_screen
          and dlg.ow_radius.value() == w.settings.overwatch_radius)
    dlg.close()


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
    at(8, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                           r[tr.cells[0].textContent] = tr.cells[1].textContent;
                         return {fp: r['Flight path'], trail: App._debug().trailCount};""",
                     lambda r: (check("history loaded on select", r["trail"] >= 80 and
                                      r["fp"].startswith("since"), r),
                                ctx.update(trail0=r["trail"]), shot("1b-history"))))
    at(8.2, lambda: js("""const d = App._debug(), cols = new Set();
                           d.trailLayer.eachLayer((l) => cols.add(l.options.color));
                           const lg = document.getElementById('alt-legend');
                           const secs = [...document.querySelectorAll('#p-fields tr.sec')].map((t) => t.textContent);
                           const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                             r[tr.cells[0].textContent] = tr.cells[1].textContent;
                           return {colors: cols.size, legend: !lg.hidden && lg.offsetWidth > 0, secs,
                                   type: r['Type'], cat: r['Category'], pos: r['Position from']};""",
                       lambda r: (check("trail coloured by altitude (climb in history) + legend",
                                        r["colors"] >= 4 and r["legend"], r),
                                  check("panel sections + aircraft fields",
                                        r["secs"][:2] == ["Aircraft", "Flight"] and r["type"]
                                        and r["cat"] and r["pos"], r))))
    at(8.25, lambda: js("""const tr = [...document.querySelectorAll('#p-fields tr:not(.sec)')]
                               .find((t) => t.cells[0].textContent === 'Squawk');
                           tr.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
                           const tip = document.getElementById('tip');
                           return {want: tr.dataset.tip, shown: !tip.hidden, text: tip.textContent};""",
                        lambda r: (check("squawk hover explanation shown",
                                         r["want"] and r["shown"] and r["text"] == r["want"], r),
                                   QTimer.singleShot(300, lambda: shot("1c-tip")))))
    at(8.27, lambda: js("""const f = App._debug().squawkInfo;
                           return {uk: f({squawk: '0003', lat: 51.1, lon: -0.4}),
                                   us: f({squawk: '1255', lat: 34.1, lon: -118.2}),
                                   de: f({squawk: '4404', lat: 49.5, lon: 11.1}),
                                   emerg: f({squawk: '7700', lat: 50, lon: 8.6}),
                                   far: f({squawk: '3412', lat: 35, lon: 140})};""",
                        lambda r: check("squawk meaning depends on region",
                                        "Surrey" in r["uk"] and "Firefighting" in r["us"]
                                        and "Nürnberg" in r["de"] and "Germany assigns" in r["de"]
                                        and r["emerg"].startswith("General emergency")
                                        and "assigned by air traffic control" in r["far"], r)))
    def photo_check(r):
        from squawk.sources.photos import MockPhotos
        want = MockPhotos().fetch(ctx["hex"])
        if want:
            check("photo shown with credit + link", r["shown"] and r["w"] > 0 and r["img"]
                  and r["cap"].startswith("© Simulated") and r["href"].startswith("https://"), r)
        else:
            check("no-photo message", r["shown"] and not r["img"] and "no photo" in r["cap"], r)
    at(8.3, lambda: js("""const b = document.getElementById('p-photo'), i = b.querySelector('img');
                           return {shown: !b.hidden, img: !i.hidden, w: i.naturalWidth,
                                   cap: b.querySelector('figcaption').textContent,
                                   href: b.querySelector('a').href};""", photo_check))
    at(8.5, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                             r[tr.cells[0].textContent] = tr.cells[1].textContent;
                           const box = document.getElementById('p-route');
                           return {from: r['From'], to: r['To'], airline: r['Airline'], header: !box.hidden,
                                   codes: box.querySelector('.codes').textContent,
                                   layers: App._debug().routeLayer.getLayers().length};""",
                       lambda r: (check("route shown on select (header, rows, map line)",
                                        r["header"] and "→" in r["codes"] and r["from"] and r["to"]
                                        and r["layers"] >= 3, r), shot("1c-route"))))

    # Settings → Display → Details panel: a bottom bar laid out like a flight strip
    BOX_JS = """const q = (s) => document.querySelector(s), box = (s) => { const r = q(s).getBoundingClientRect();
                  return [Math.round(r.left), Math.round(r.top), Math.round(r.right), Math.round(r.bottom)]; };"""
    def bar_check(r):
        W, H, (l, t, rt, b) = r["W"], r["H"], r["panel"]
        check("bottom bar: edge to edge, bottom fifth to quarter of the window",
              l == 0 and rt == W and b == H and 0.18 <= (b - t) / H <= 0.26, r)
        check("bottom bar: photo, then callsign, then key figures in one row with it",
              r["photo"][2] <= r["header"][0] and r["header"][2] <= r["now"][0] and r["now"][2] == rt
              and r["now"][1] == r["header"][1] and r["now"][3] == r["header"][3] and r["boxes"] == 4, r)
        check("bottom bar: under the figures, one column per section side by side; they scroll",
              r["fields"][1] == r["now"][3] and r["fields"][0] == r["now"][0] and len(r["secs"]) >= 3
              and len({y for x, y in r["secs"][:3]}) == 1 and len({x for x, y in r["secs"]}) >= 3
              and r["scroll"], r)
        check("bottom bar: route credit along the bottom, map credit above the bar",
              r["credit"] is None or (r["credit"][3] <= b and r["credit"][0] == r["header"][0]), r)
        check("bottom bar: map credit above it", r["osm"][3] <= t, r)
    at(9, lambda: js(BOX_JS + """App.setStyle({details: 'bar', motion: false});
                      q('#tip').hidden = true;  // left from the hover check
                      const f = q('#p-fields'), secs = [...f.querySelectorAll('tr.sec')].map((s) => {
                        const b = s.getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top)]; });
                      return {W: innerWidth, H: innerHeight, panel: box('#panel'), photo: box('#p-photo'),
                              header: box('#panel header'), now: box('#p-now'), fields: box('#p-fields'),
                              boxes: q('#p-now').children.length, secs,
                              credit: q('#p-credit').hidden ? null : box('#p-credit'),
                              osm: box('.leaflet-control-attribution'), scroll: f.scrollHeight > f.clientHeight};""",
                     bar_check))
    at(9.3, lambda: shot("1d-bar"))  # offscreen grab() lags a frame behind a change
    at(9.4, lambda: js("document.getElementById('p-fields').scrollTop = 40; return 1", lambda _: None))
    at(9.6, lambda: js(BOX_JS + """
                       const tr = [...document.querySelectorAll('#p-fields tr:not(.sec)')]
                           .find((t) => t.cells[0].textContent === 'Squawk');
                       tr.dispatchEvent(new MouseEvent('mouseover', {bubbles: true}));
                       return {W: innerWidth, panel: box('#panel'), now: box('#p-now'), scrolled: q('#p-fields').scrollTop,
                               fields: box('#p-fields'), sec: box('#p-fields tr.sec'),
                               tip: q('#tip').hidden ? null : box('#tip')};""",
                       lambda r: (check("bottom bar: the fields scroll, figures and section titles stay",
                                        r["scrolled"] > 0 and r["now"][1] == r["panel"][1] + 1
                                        and r["sec"][1] == r["fields"][1], r),
                                  check("bottom bar: hover explanation above the bar, inside the window",
                                        r["tip"] and r["tip"][0] >= 0 and r["tip"][2] <= r["W"]
                                        and r["tip"][3] <= r["panel"][1], r))))
    at(9.9, lambda: shot("1e-bar-scrolled"))
    FLOAT_JS = BOX_JS + """document.getElementById('tip').hidden = true;
        return {W: innerWidth, H: innerHeight, panel: box('#panel'), legend: box('#alt-legend'),
                osm: box('.leaflet-control-attribution')};"""
    def float_check(r, wide):
        (l, t, rt, b), H = r["panel"], r["H"]
        check(f"floating bar ({r['W']} px): a centred card, at most 1120 px, off the bottom edge",
              l >= 8 and b <= H - 8 and rt - l <= 1120 and abs(l - (r["W"] - rt)) <= 1, r)
        if wide:  # the card leaves the corners free: legend and map credit where they usually sit
            check("floating bar, wide window: legend and map credit stay at the bottom, clear of the card",
                  r["legend"][3] == H - 22 and r["legend"][2] < l and r["osm"][3] == H and r["osm"][0] > rt, r)
        else:  # the card reaches under them: they move up above it
            check("floating bar, narrow window: legend and map credit move up above the card",
                  r["legend"][3] <= t and r["osm"][3] <= t, r)
    at(10, lambda: js("App.setStyle({details: 'float'});" + FLOAT_JS, lambda r: float_check(r, False)))
    at(10.3, lambda: shot("1f-bar-float"))
    at(10.4, lambda: w.resize(1920, 1000))
    at(10.9, lambda: js(FLOAT_JS, lambda r: float_check(r, True)))
    at(11.2, lambda: shot("1g-bar-float-wide"))
    at(11.3, lambda: w.resize(1280, 800))
    at(11.6, lambda: js("App.setStyle({details: 'side', motion: true}); return 1", lambda _: None))
    at(18, lambda: state(lambda s: check("trail grows over polls", s["trail"] > ctx["trail0"],
                                         f"{ctx['trail0']} -> {s['trail']}")))
    at(18.5, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                              r[tr.cells[0].textContent] = tr.cells[1].textContent; return r;""",
                        lambda r: (log("panel fields:", r),
                                   check("dual units", " ft · " in r.get("Altitude", "") and
                                         " kt · " in r.get("Ground speed", ""), r.get("Altitude")))))

    def esc():
        w.webview.setFocus()
        QTest.keyClick(w.webview.focusProxy() or w.webview, Qt.Key_Escape)
    at(19, esc)
    at(20, lambda: state(lambda s: check("Esc deselects", s["sel"] is None and not s["panel"], s)))
    at(20.2, lambda: js("""const d = App._debug();
                           return [d.routeLayer.getLayers().length, d.trailLayer.getLayers().length,
                                   document.getElementById('alt-legend').hidden,
                                   document.getElementById('p-photo').hidden];""",
                        lambda n: check("deselect removes route line, trail, legend and photo",
                                        n == [0, 0, True, True], n)))
    # a poll without the aircraft (e.g. the fetch area moved): the page still shows it, and
    # selecting it must still find its callsign for the route
    # getAnimations() flushes styles, so it sees what select() just started
    MOTION_JS = """App.select(%s);
        const a = document.getAnimations();
        return {ring: a.some((x) => x.animationName === 'acquire'),
                panel: a.filter((x) => x.effect.target.id === 'panel').map((x) => x.transitionProperty).sort()};"""
    at(20.4, lambda: (w._on_fetch_done(w.gen, [a for h, a in w.known.items() if h != ctx["hex"]]),
                      js(MOTION_JS % json.dumps(ctx["hex"]), lambda r: check(
                          "select: ring closes in, panel fades and slides in",
                          r["ring"] and r["panel"] == ["opacity", "translate"], r))))
    at(20.9, lambda: js(f"""const e = App._debug().store.get({json.dumps(ctx['hex'])});
                            return {{sel: App.stats().selected, route: e && e.route && e.route.state}};""",
                        lambda r: check("route found for an aircraft missing from the last poll",
                                        r["sel"] == ctx["hex"] and r["route"] == "ok", r)))
    at(20.95, lambda: js("App.setStyle({motion: false}); App.deselect(); document.body.offsetWidth;"
                         + (MOTION_JS % json.dumps(ctx["hex"])).replace("return", "App.setStyle({motion: true}); return", 1),
                         lambda r: check("Animations off: no ring, no panel transition",
                                         not r["ring"] and not r["panel"], r)))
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
    WIDE_JS = "return [...App._debug().store.values()].filter((e) => e.d.on_ground).length;"
    at(32.6, lambda: state(lambda s: (
        ctx.update(wide=s["count"]),
        check("zoomed-out notice", s["notice"] and "sample" in s["notice"], s["notice"]),
        check("zoomed out: a thinned sample", 0 < s["count"] < len(w.source.all(0)),
              (s["count"], len(w.source.all(0)))),
        shot("3-zoomed-out"))))
    at(32.7, lambda: js(WIDE_JS, lambda n: check("zoomed out: no aircraft on the ground", n == 0, n)))
    at(32.8, lambda: check("view radius capped at 250", w.view["radius_nm"] <= 250 and w.view["capped"],
                           w.view))
    at(33.2, lambda: js("App._debug().map.setZoom(8); return 1", lambda _: None))
    at(34.5, lambda: state(lambda s: check("zoomed back in: every aircraft again",
                                           s["count"] > ctx["wide"] and not s["notice"],
                                           (s["count"], ctx["wide"], s["notice"]))))

    # Overwatch: pin on an aircraft -> lock-on; pin over empty ocean -> standby; off -> gone
    def ow_pin_on_aircraft():
        a = next(a for h, a in w.known.items() if not a.get("on_ground") and not a.get("emergency")
                 and h not in w.history)  # cached history would be shown for free
        ow_template.update(a)  # for the injected aircraft further down
        w._on_overwatch_pinned(a["lat"], a["lon"])
        w.ow_action.setChecked(True)
    ow_template = {}
    at(35, ow_pin_on_aircraft)
    OW_STATE = """const d = App._debug(), m = d.map, st = document.getElementById('ow-status');
                  const e = d.ow.target && d.store.get(d.ow.target);
                  const off = e ? m.latLngToContainerPoint([e.d.lat, e.d.lon])
                                   .distanceTo(m.latLngToContainerPoint(m.getCenter())) : null;
                  return {target: d.ow.target, sel: App.stats().selected, zoom: m.getZoom(), off,
                          standby: d.ow.standby, status: st.hidden ? null : st.textContent,
                          layers: d.owLayer.getLayers().length,
                          pinOff: d.ow.pin ? m.latLngToContainerPoint(d.ow.pin).distanceTo(m.getSize().divideBy(2)) : null};"""
    at(37, lambda: js(OW_STATE, lambda s: (
        check("overwatch locks on: selected, tracking zoom, centred",
              s["target"] and s["sel"] == s["target"] and s["zoom"] == 11 and s["off"] < 20
              and "tracking" in (s["status"] or "").lower(), s), shot("4-overwatch-tracking"))))
    at(37.5, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                              r[tr.cells[0].textContent] = tr.cells[1].textContent; return r['Flight path'];""",
                        lambda fp: check("overwatch skips history by default (and loads none)",
                                         "Overwatch doesn't load history" in (fp or ""), fp)))
    # tapping another aircraft hands it to Overwatch; tapping the map gives control back
    TAP_OTHER = """const d = App._debug(), b = d.map.getBounds();
                   for (const [h, e] of d.store) if (h !== d.ow.target && !e.d.on_ground
                       && b.contains([e.d.lat, e.d.lon])) { e.marker.fire('click'); return h; }
                   return null;"""
    at(38, lambda: js(TAP_OTHER, lambda h: ow_template.update(tapped=h)))
    at(39.5, lambda: js(OW_STATE, lambda s: check(
        "overwatch follows a tapped aircraft instead of its own pick",
        s["target"] == ow_template.get("tapped") and s["sel"] == s["target"] and s["off"] < 20
        and "following your pick" in (s["status"] or "").lower(), s)))
    at(40, lambda: js("App._debug().map.fire('click'); return 1", lambda _: None))
    at(41.5, lambda: js(OW_STATE, lambda s: check(
        "tap on the map: overwatch picks and selects again",
        s["target"] and s["sel"] == s["target"] and "tracking" in (s["status"] or "").lower(), s)))
    # ⌖ changes only the view: a tapped aircraft stays followed; off zooms back to it
    at(42, lambda: js(TAP_OTHER, lambda h: ow_template.update(tapped2=h)))
    at(42.6, lambda: js("document.querySelector('.centred-control a').click(); return 1", lambda _: None))
    at(43.2, lambda: js(OW_STATE, lambda s: check(
        "⌖ on keeps the tapped aircraft followed and selected, pin centred, zoom kept",
        s["target"] == ow_template.get("tapped2") and s["sel"] == s["target"] and s["pinOff"] < 3
        and s["zoom"] == 11
        and "following your pick" in (s["status"] or "").lower() and w.settings.overwatch_centered, s)))
    at(43.3, lambda: js("document.querySelector('.centred-control a').click(); return 1", lambda _: None))
    at(43.9, lambda: js(OW_STATE, lambda s: check(
        "⌖ off: back to the tracking zoom on the same aircraft",
        s["target"] == ow_template.get("tapped2") and s["zoom"] == 11 and s["off"] < 20
        and not w.settings.overwatch_centered, s)))
    at(44, lambda: js(OW_STATE, lambda s: check("overwatch keeps it centred after polls",
                                                s["target"] and s["off"] < 20, s)))
    # × closes the details; Overwatch keeps tracking without them (it used to pick the same one again)
    at(44.1, lambda: js("const t = App._debug().ow.target; document.getElementById('panel-close').click(); return t",
                        lambda t: ow_template.update(closed=t)))
    at(44.3, lambda: js("App.setOverwatch({});" + OW_STATE.replace(
                            "return {", "return {panel: !document.getElementById('panel').hidden, ", 1),
                        lambda s: check("× with Overwatch on: details closed, still tracking the same aircraft",
                                        s["sel"] is None and not s["panel"] and s["target"]
                                        and s["target"] == ow_template.get("closed")
                                        and not s["standby"] and s["status"], s)))
    at(44.5, lambda: w._on_overwatch_pinned(0.0, -30.0))  # mid-Atlantic, no mock traffic
    at(46, lambda: js(OW_STATE, lambda s: (
        check("empty circle -> standby view, nothing selected",
              s["target"] is None and s["sel"] is None and s["standby"] and s["pinOff"] < 3
              and "standby" in (s["status"] or "").lower(), s), shot("4b-overwatch-standby"))))
    # ◎ is hidden while Overwatch is on
    at(46.2, lambda: js("const c = document.querySelector('.pin-control'); return c.hidden || !c.offsetWidth",
                        lambda hidden: check("◎ hidden while Overwatch is on", hidden is True, hidden)))
    at(46.5, lambda: w.radar_action.setChecked(True))
    at(47.5, lambda: (shot("4c-overwatch-standby-radar"), w.radar_action.setChecked(False)))
    # the user zooms and drags: the next step recentres on the pin but keeps their zoom
    at(47.6, lambda: js("""const m = App._debug().map, z = m.getZoom() + 2;
                           m.setZoom(z, {animate: false}); m.panBy([150, 90], {animate: false});
                           m.fire('resize'); return z;""", lambda z: ow_template.update(myzoom=z)))
    at(47.95, lambda: js("""const d = App._debug(), m = d.map;
                            return {zoom: m.getZoom(), standby: d.ow.standby,
                                    off: m.latLngToContainerPoint(d.ow.pin).distanceTo(m.getSize().divideBy(2))};""",
                         lambda s: check("standby: the user's zoom stays, the map still recentres on the pin",
                                         s["standby"] and s["zoom"] == ow_template.get("myzoom") and s["off"] < 3, s)))
    at(48, lambda: w.ow_action.setChecked(False))
    # ◎ button: back to the pin (still mid-Atlantic) after looking elsewhere, keeping zoom 12
    at(49.1, lambda: js("App._debug().map.setView([50, 8], 12, {animate: false}); return 1", lambda _: None))
    at(49.3, lambda: js("document.querySelector('.pin-control a').click(); return 1", lambda _: None))
    at(49.45, lambda: js("""const d = App._debug(), m = d.map, c = document.querySelector('.pin-control');
                            return {shown: !c.hidden && c.offsetWidth > 0,
                                    off: m.latLngToContainerPoint(d.ow.pin).distanceTo(m.getSize().divideBy(2)),
                                    zoom: m.getZoom()};""",
                         lambda s: check("◎ button centres the map on the pin, zoom kept",
                                         s["shown"] and s["off"] < 3 and s["zoom"] == 12, s)))
    at(49, lambda: js(OW_STATE, lambda s: check("overwatch off: status hidden",
                                                s["status"] is None and s["target"] is None, s)))

    # Overwatch triggers + inner circles, with injected aircraft over the empty Atlantic:
    # closer civil one vs farther military one (trigger), then one inside the 1 km Overhead circle.
    def ow_inject(*planes):
        base = dict(ow_template, on_ground=False, emergency=False, military=False,
                    category="A3", mach=None, seen_s=0, alt_ft=3000)
        ac = [dict(base, hex=h, callsign=cs, reg=None, lat=lat, lon=-30.0, military=mil)
              for h, cs, lat, mil in planes]
        w.js(f"App.update({json.dumps({'aircraft': ac, 'merge': True})})")
    OW_IN = """const d = App._debug(), st = document.getElementById('ow-status'),
                  t = document.getElementById('toast');
               return {target: d.ow.target, status: st.hidden ? null : st.textContent,
                       toast: t.hidden ? null : t.textContent, toastBg: getComputedStyle(t).backgroundColor, layers: d.owLayer.getLayers().length,
                       ring: [...d.store.values()].filter(e => e.el.classList.contains('ow-in'))
                                                  .map(e => e.d.hex)};"""
    def ow_triggers_on():
        w.settings.overwatch_triggers = ["military"]
        w.settings.overwatch_circles = [{"name": "Overhead", "diameter_km": 1.0, "priority": False}]
        w.ow_action.setChecked(True)  # pin is still mid-Atlantic
    at(49.5, ow_triggers_on)
    at(50, lambda: ow_inject(("f00001", "CIV1", 0.05, False), ("f00002", "MIL1", -0.2, True)))
    at(51, lambda: js(OW_IN, lambda s: check(
        "trigger: farther military beats closer civil, toast shown (not red: it's no error)",
        s["target"] == "f00002" and "military in range" in (s["toast"] or "")
        and s["toastBg"] == "rgb(11, 12, 13)"
        and s["layers"] == 3 and not s["ring"], s)))
    at(51.5, lambda: ow_inject(("f00003", "OVH1", 0.002, False)))
    at(52.5, lambda: js(OW_IN, lambda s: (check(
        "overhead circle lists aircraft + ring, military stays tracked",
        s["target"] == "f00002" and "Overhead: OVH1 3,000 ft" in (s["status"] or "")
        and s["ring"] == ["f00003"], s), shot("4d-overwatch-overhead"))))
    def ow_priority():
        w.settings.overwatch_circles = [{"name": "Overhead", "diameter_km": 1.0, "priority": True}]
        w._overwatch_changed()
        ow_inject(("f00001", "CIV1", 0.05, False), ("f00002", "MIL1", -0.2, True),
                  ("f00003", "OVH1", 0.002, False))
    at(53, ow_priority)
    at(54, lambda: js(OW_IN, lambda s: check(
        "priority circle beats the military trigger",
        s["target"] == "f00003" and "in Overhead" in (s["toast"] or ""), s)))
    at(54.1, lambda: js("""const c = document.querySelector('.centred-control'), b = c.getBoundingClientRect(),
                              t = document.getElementById('ow-status').getBoundingClientRect();
                           const r = {shown: !c.hidden && c.offsetWidth > 0,
                                      icons: document.querySelectorAll('.pin-control svg, .centred-control svg').length,
                                      overlap: b.right > t.left && t.right > b.left && b.bottom > t.top && t.bottom > b.top};
                           c.querySelector('a').click(); return r;""",
                        lambda s: check("⌖ shown while Overwatch is on, not under the status line; ◎ ⌖ drawn as SVG",
                                        s["shown"] and not s["overlap"] and s["icons"] == 2, s)))
    at(54.8, lambda: js("""const d = App._debug(), m = d.map,
                                  a = getComputedStyle(document.querySelector('.centred-control a'));
                            return {target: d.ow.target, sel: App.stats().selected, fg: a.color, bg: a.backgroundColor,
                                    off: m.latLngToContainerPoint(d.ow.pin).distanceTo(m.getSize().divideBy(2))};""",
                         lambda s: (check("⌖ click -> centred overwatch: tracks + selects, pin centred, stored",
                                          s["target"] and s["sel"] == s["target"] and s["off"] < 3
                                          and w.settings.overwatch_centered, s),
                                    check("⌖ on: white on ink, readable",
                                          s["fg"] == "rgb(255, 255, 255)" and s["bg"] == "rgb(11, 12, 13)", s))))
    at(54.9, lambda: js("document.querySelector('.centred-control a').click(); return 1",
                        lambda _: None))
    at(55.0, lambda: w.ow_action.setChecked(False))
    at(55.5, lambda: js(OW_IN, lambda s: check("overwatch off: rings cleared, ⌖ toggled back off",
                                               not s["ring"] and not w.settings.overwatch_centered, s)))
    # no track in the data: the icon points where the aircraft moved (south-east), not north
    def no_track(lat, lon):
        a = dict(ow_template, hex="f00010", callsign="NOTRK", reg=None, lat=lat, lon=lon,
                 track_deg=None, on_ground=False, emergency=False, seen_s=0)
        w.js(f"App.update({json.dumps({'aircraft': [a], 'merge': True})})")
    at(55.6, lambda: no_track(10.0, -30.0))
    at(55.8, lambda: no_track(9.99, -29.99))
    at(56.2, lambda: js("const e = App._debug().store.get('f00010'); return [e.course, e.rot.style.transform]",
                        lambda r: check("icon without track points along its movement (SE)",
                                        r and 130 < r[0] < 140 and "rotate(135deg)" in r[1], r)))
    if sys.platform != "win32":  # killing the page process: not tried on Windows
        def kill_page():
            import os
            import signal
            os.kill(w.page.renderProcessPid(), signal.SIGKILL)
        at(56.4, lambda: js("App._debug().map.setView([50.04, 8.56], 8); return 1", lambda _: None))  # traffic
        at(57.5, kill_page)
        at(61, lambda: js("return {...App.stats(), map: !!App._debug().map}", lambda r: check(
            "page process killed -> page reloaded with aircraft", w.js_ready and r and r["map"]
            and r["count"] > 0, r)))

    # A world snapshot that fails (OpenSky credits used up, 429 for an hour) must not hold back
    # the area source once the user zooms back in.
    class NoWorld:
        def fetch_world(self):
            from squawk.sources import SourceError
            raise SourceError("OpenSky: rate limited (HTTP 429)", 3600)

    def world_fails():
        w.world = None  # no cached snapshot: the next zoomed-out view asks the world source
        w.world_source = lambda: NoWorld()
        js("App._debug().map.setZoom(3); return 1", lambda _: None)
    at(61.3, world_fails)
    at(62.8, lambda: (check("zoomed out: a failed world snapshot is reported", w.error and "429" in w.error, w.error),
                      js("App._debug().map.setZoom(8); return 1", lambda _: ctx.update(zoom_in=time.monotonic()))))
    at(65.0, lambda: (check("zoomed back in: area updates go on despite the world source's backoff",
                            w.error is None and (w.last_update or 0) > ctx["zoom_in"],
                            (w.error, w.last_update, ctx["zoom_in"])),
                      w.__dict__.pop("world_source", None)))

    def settings_keep_poller():
        """Saving Settings without a new key or credentials keeps the source, its backoff and pacing."""
        from squawk.dialog import SettingsDialog
        kr, w.settings.keyring = w.settings.keyring, None  # never write to the real keyring
        src = w.source
        w.backoff.fail(w.interval, 3600)
        w._schedule(3600)
        w._apply_settings(SettingsDialog(w.settings, w))
        check("Settings saved unchanged: same source, backoff kept, no request sent",
              w.source is src and w.backoff.active and not w.in_flight,
              (w.source is src, w.backoff.delay, w.in_flight))
        dlg = SettingsDialog(w.settings, w)
        dlg.lolkey.setText("test-key")
        w._apply_settings(dlg)
        check("Settings with a new adsb.lol key: source rebuilt, polling again",
              w.source is not src and not w.backoff.active)
        w.settings.adsblol_key = ""
        w.settings.keyring = kr
    at(65.2, settings_keep_poller)

    # Text selected in the details (e.g. to copy the hex) must survive the panel's 1 s refresh.
    at(65.3, lambda: js("""const d = App._debug(), b = d.map.getBounds();
                           const e = [...d.store.values()].find((e) => !e.d.on_ground && b.contains([e.d.lat, e.d.lon]));
                           App.select(e.d.hex); return e.d.hex;""", lambda _: None))
    at(65.9, lambda: js("""const td = [...document.querySelectorAll('#p-fields td')]
                             .find((t) => /^[0-9A-F]{6}$/.test(t.textContent));
                           getSelection().selectAllChildren(td); return getSelection().toString();""",
                        lambda t: ctx.update(copied=t)))
    at(67.4, lambda: js("const t = getSelection().toString(); getSelection().removeAllRanges(); App.deselect(); return t;",
                        lambda t: check("text selected in the details survives the 1 s refresh (copying the hex)",
                                        ctx.get("copied") and t == ctx["copied"], (ctx.get("copied"), t))))
    at(67.5, lambda: settings_check(720, "desktop"))  # last: it waits for each tab's animation (~1.2 s)
    END = 70

# ------------------------------------------------------------------ round screen (720×720)
elif mode == "round":
    ctx = {}
    # Every visible element's box must lie inside the circle inscribed in the window.
    ROUND_JS = """
      const W = innerWidth, H = innerHeight, R = Math.min(W, H) / 2;
      const out = (el) => { if (!el || el.hidden || !el.offsetWidth) return null;
        const r = el.getBoundingClientRect();
        const far = Math.max(...[[r.left, r.top], [r.right, r.top], [r.left, r.bottom], [r.right, r.bottom]]
                              .map(([x, y]) => Math.hypot(x - W / 2, y - H / 2)));
        return Math.round(far - R); };  // > 0: sticks out of the circle by that many px
      const q = (s) => document.querySelector(s);
      const d = App._debug(), m = d.map, e = App.stats().selected && d.store.get(App.stats().selected);
      const p = q('#panel').getBoundingClientRect(), bd = q('#band').getBoundingClientRect();
      return {W, H, round: document.body.classList.contains('round'),
              menu: out(q('#round-menu')), zoom: out(q('.leaflet-control-zoom')), pinbtn: out(q('.pin-control')),
              centbtn: out(q('.centred-control')), now: out(q('#p-now')),
              nowVals: [...document.querySelectorAll('#p-now div')].map(x => x.textContent),
              attr: out(q('.leaflet-control-attribution')), panel: out(q('#panel')),
              tip: out(q('#tip')), ow: out(q('#ow-status')), toast: out(q('#toast')),
              notice: out(q('#notice')), panelTop: p.top,
              band: q('#band').offsetWidth ? [Math.round(bd.left), Math.round(bd.top), Math.round(bd.right),
                                                Math.round(bd.bottom)] : null,
              acY: e ? m.latLngToContainerPoint([e.d.lat, e.d.lon]).y : null,
              standby: d.ow.standby, target: d.ow.target,
              pinOff: d.ow.pin ? m.latLngToContainerPoint(d.ow.pin).distanceTo(m.getSize().divideBy(2)) : null};
    """
    def inside(s, *keys):
        return all(s[k] is None or s[k] <= 0 for k in keys)

    def round_js(cb):
        js(ROUND_JS, cb)
    at(5, lambda: round_js(lambda s: (
        check("round: toolbar + status bar hidden, page fills the window",
              not w.toolbar.isVisible() and not w.statusBar().isVisible() and s["round"]
              and s["W"] == 720 and s["H"] == 720, s),
        check("round: menu button, zoom buttons, map credit inside the circle; no ◎ without a pin",
              s["menu"] is not None and s["zoom"] is not None and s["attr"] is not None
              and s["pinbtn"] is None and inside(s, "menu", "zoom", "attr"), s), shot("r1-round"))))

    def tap_aircraft():
        js("""const d = App._debug(), b = d.map.getBounds().pad(-0.3);
              for (const [h, e] of d.store) if (!e.d.on_ground && e.d.callsign && b.contains([e.d.lat, e.d.lon]))
                { e.marker.fire('click'); return h; } return null;""", lambda h: ctx.update(hex=h))
    at(6, tap_aircraft)
    at(7, lambda: round_js(lambda s: (
        check("round: info panel inside the circle, tapped aircraft above it",
              s["panel"] is not None and inside(s, "panel") and s["acY"] is not None
              and s["acY"] < s["panelTop"] - 20, s),
        check("round: solid band across the bottom third, edge to edge",
              s["band"] and s["band"][0] == 0 and s["band"][2] == 720 and s["band"][3] == 720
              and 440 < s["band"][1] < 480, s["band"]), shot("r2-selected"))))
    at(7.5, lambda: js("""const tr = [...document.querySelectorAll('#p-fields tr:not(.sec)')]
                              .find((t) => t.cells[0].textContent === 'Squawk');
                          tr.dispatchEvent(new MouseEvent('mouseover', {bubbles: true})); return 1;""",
                       lambda _: None))
    at(8, lambda: round_js(lambda s: (
        check("round: explanation tooltip inside the circle", s["tip"] is not None and inside(s, "tip"), s),
        shot("r3-tip"))))
    at(8.5, lambda: js("const p = document.getElementById('panel'); p.scrollTop = 1e6; return p.scrollTop", 
                       lambda top: check("round: panel scrolls (rest of the table reachable)", top and top > 0, top)))

    def open_menu():
        w._show_menu()
        QTimer.singleShot(400, check_menu)

    def check_menu():
        menu = app.activePopupWidget()
        ok = menu is not None
        if ok:
            g = menu.geometry()
            c = w.mapToGlobal(w.rect().center())
            far = max(((x - c.x()) ** 2 + (y - c.y()) ** 2) ** 0.5
                      for x in (g.left(), g.right()) for y in (g.top(), g.bottom()))
            names = [a.text() for a in menu.actions() if a.text()]
            ok = far <= 360 and "Settings…" in names and "Overwatch" in names
            menu.close()
        check("round: ☰ menu opens inside the circle with the toolbar's actions", ok,
              names if menu else "no popup")
    at(9, lambda: js("document.getElementById('round-menu').click(); return 1", lambda _: None))
    at(9.5, lambda: (check("round: ☰ button asks Python for the menu", app.activePopupWidget() is not None),
                     app.activePopupWidget() and app.activePopupWidget().close()))
    at(10, open_menu)

    def ow_on():
        js("App.deselect(); return 1", lambda _: None)
        a = next(a for h, a in w.known.items() if not a.get("on_ground") and not a.get("emergency"))
        w._on_overwatch_pinned(a["lat"], a["lon"])
        w.ow_action.setChecked(True)
    at(11, ow_on)
    at(13, lambda: round_js(lambda s: (
        check("round: overwatch tracks with the aircraft above the panel, status inside",
              s["target"] and s["acY"] is not None and s["acY"] < s["panelTop"] - 20
              and inside(s, "panel", "ow", "toast"), s),
        check("round: key figures visible inside the circle, 4 values",
              s["now"] is not None and inside(s, "now") and len(s["nowVals"]) == 4
              and all(v and v != "—" for v in s["nowVals"][:3]), s),
        check("round: ◎ hidden while Overwatch is on, ⌖ inside the circle",
              s["pinbtn"] is None and s["centbtn"] is not None and inside(s, "centbtn"), s),
        shot("r4-tracking"))))
    at(13.1, lambda: js("""const r = (id) => document.getElementById(id).getBoundingClientRect();
        App.setError('adsb.fi: request timed out'); App.toast('Overwatch: MIL1 military in range');
        const o = r('ow-status'), n = r('notice'), t = r('toast');
        App.setError(null); document.getElementById('toast').hidden = true;
        return {ow: [o.top, o.bottom], notice: [n.top, n.bottom], toast: [t.top, t.bottom]};""",
                        lambda b: check("round: status, error notice and toast don't overlap",
                                        b["ow"][1] <= b["notice"][0] and b["notice"][1] <= b["toast"][0], b)))
    at(13.5, lambda: w._on_overwatch_centered(True))
    at(14.2, lambda: js("""const d = App._debug(), m = d.map,
                              band = document.getElementById('band').getBoundingClientRect();
                           return {sel: App.stats().selected, target: d.ow.target, bandTop: band.top,
                                   pinY: m.latLngToContainerPoint(d.ow.pin).y};""",
                        lambda s: (check("round + Centred: pin above the details band",
                                         s["target"] and s["sel"] == s["target"] and s["bandTop"] > 0
                                         and 0 < s["pinY"] < s["bandTop"], s),
                                   shot("r4b-centred"))))
    at(14.3, lambda: w._on_overwatch_centered(False))
    at(15, lambda: w._on_overwatch_pinned(0.0, -30.0))  # mid-Atlantic, no mock traffic
    at(16.5, lambda: round_js(lambda s: check("round: standby centres the watch circle",
                                            s["standby"] and s["pinOff"] < 3, s)))
    at(17, lambda: js("App._debug().map.panBy([150, 90], {animate: false}); return 1", lambda _: None))
    at(17.5, lambda: round_js(lambda s: check("round: tooltip and band gone after deselect, map dragged off-centre",
                                            s["tip"] is None and s["band"] is None and s["pinOff"] > 100, s)))
    at(24.5, lambda: round_js(lambda s: (check("standby re-centres after the map was dragged",
                                             s["standby"] and s["pinOff"] < 3, s), shot("r5-standby"))))
    def radar_black():
        w.settings.radar_background = "black"  # longest map credit (+ Natural Earth)
        w.radar_action.setChecked(True)
    at(25, radar_black)
    at(26.5, lambda: round_js(lambda s: (check("round radar: everything inside the circle",
                                             inside(s, "menu", "zoom", "attr", "ow"), s), shot("r6-radar"))))
    at(26.7, lambda: w.ow_action.setChecked(False))
    at(26.9, lambda: round_js(lambda s: check("round: ◎ shown with Overwatch off, inside the circle",
                                              s["pinbtn"] is not None and inside(s, "pinbtn", "zoom"), s)))

    def touch_scroll():
        """A finger drag scrolls a Settings tab (QScroller), as on the Pi's touch screen."""
        from PySide6.QtCore import QPoint

        from squawk.dialog import SettingsDialog
        timer.stop()  # the waits below must not run later steps
        side = int(min(w.width(), w.height()) / 1.5)
        dlg = SettingsDialog(w.settings, w)
        dlg.resize(side, side)
        dlg.show()
        dlg.tabs.setCurrentIndex(1)  # Overwatch: taller than the dialog
        QTest.qWait(400)
        sc = dlg.tabs.widget(1)
        vp, bar, dev = sc.viewport(), sc.verticalScrollBar(), QTest.createTouchDevice()
        p = QPoint(vp.width() - 40, vp.height() - 30)
        QTest.touchEvent(vp, dev).press(0, p, vp)
        for i in range(1, 16):
            QTest.qWait(16)
            QTest.touchEvent(vp, dev).move(0, p - QPoint(0, 14 * i), vp)
        QTest.touchEvent(vp, dev).release(0, p - QPoint(0, 210), vp)
        QTest.qWait(800)
        check("round: a finger drag scrolls the Settings tab", bar.maximum() > 0 and bar.value() > 0,
              (bar.value(), bar.maximum()))
        dlg.close()
        timer.start()

    def confirm_leave():
        """Leave round screen mode asks first (on a round display there's no way back by touch)."""
        seen = {}

        def answer():
            box = app.activeModalWidget()
            if box:
                g, c = box.geometry(), w.mapToGlobal(w.rect().center())
                seen["far"] = max(((x - c.x()) ** 2 + (y - c.y()) ** 2) ** 0.5
                                  for x in (g.left(), g.right()) for y in (g.top(), g.bottom()))
                seen["buttons"] = [b.text() for b in box.buttons()]
                box.grab().save(f"{SHOTS}/r7-leave.png")
                next(b for b in box.buttons() if b.text() == "Stay").click()
        timer.stop()
        QTimer.singleShot(300, answer)
        w._confirm_leave_round()
        timer.start()
        check("round: Leave round screen mode asks first, inside the circle; Stay keeps the mode",
              w.settings.round_screen and seen.get("far", 999) <= 360 and "Leave" in seen.get("buttons", []), seen)
    at(26.92, touch_scroll)
    at(26.95, lambda: settings_check(int(min(w.width(), w.height()) / 1.5), "round"))  # as _open_settings
    at(26.97, confirm_leave)
    at(27, lambda: w._leave_round())
    at(28, lambda: round_js(lambda s: check("leaving round mode brings the toolbar back",
                                              w.toolbar.isVisible() and not s["round"], s)))
    END = 28.5

# ------------------------------------------------------------------ desktop widget
elif mode == "widget":
    from PySide6.QtCore import QPoint
    ctx = {}
    WIDGET_JS = """
      const d = App._debug(), m = d.map, q = (s) => document.querySelector(s);
      const shown = (s) => { const e = q(s); return !!e && e.offsetWidth > 0; };
      const c = d.owLayer.getLayers()[0], b = c && c.getBounds();
      const nw = b && m.latLngToContainerPoint(b.getNorthWest()), se = b && m.latLngToContainerPoint(b.getSouthEast());
      return {widget: document.body.classList.contains('widget'), size: [m.getSize().x, m.getSize().y],
              zoom: m.getZoom(), snap: m.options.zoomSnap, drag: m.dragging.enabled(),
              centre: m.latLngToContainerPoint(d.ow.pin || [0, 0]).distanceTo(m.getSize().divideBy(2)),
              circle: b ? [Math.round(se.x - nw.x), Math.round(se.y - nw.y)] : null,
              target: d.ow.target, sel: App.stats().selected, trail: d.trailCount, pin: d.ow.pin,
              panel: shown('#panel'), status: shown('#ow-status'), toast: shown('#toast'),
              zoomButtons: shown('.leaflet-control-zoom'), attr: shown('.leaflet-control-attribution'),
        };
    """

    def wjs(cb):
        js(WIDGET_JS, cb)
    at(4, lambda: w.set_widget_mode(True))  # no pin yet
    at(4.3, lambda: state(lambda s: check("widget: refused without a pin, with a hint",
                                          not w.in_widget and w.isVisible() and not w.settings.widget_on
                                          and s["toast"] and "pin" in s["toast"], s["toast"])))

    def ctrl_w():  # on the page, where the focus is
        w.webview.window().activateWindow()
        QTest.keyClick(w.webview.focusProxy(), Qt.Key_W, Qt.ControlModifier)

    def widget_on():
        a = next(a for a in w.known.values() if not a.get("on_ground") and not a.get("emergency"))
        w.settings.overwatch_triggers = ["supersonic"]  # no mock aircraft is: nothing pops up by itself
        w._on_overwatch_pinned(a["lat"], a["lon"])
        ctx["template"] = dict(a)
        ctrl_w()
    at(5, widget_on)
    at(7.5, lambda: wjs(lambda s: (
        ctx.update(view=(s["zoom"], s["centre"])),
        check("widget: Ctrl+W: the page moved into the 320 px widget window, the full window is hidden",
              w.in_widget and w.widget_win.isVisible() and not w.isVisible() and not w.icon_win.isVisible()
              and w.webview.window() is w.widget_win and s["size"] == [320, 320]
              and w.settings.widget_on and w.settings.overwatch_on, s["size"]),
        check("widget: only the map (no panel, status, toast, zoom buttons; credit kept)",
              s["widget"] and not (s["panel"] or s["status"] or s["toast"] or s["zoomButtons"]) and s["attr"], s),
        check("widget: the whole watch circle fills the window, pin centred, map fixed",
              s["centre"] < 1 and s["circle"] and all(300 <= v <= 320 for v in s["circle"])
              and s["snap"] == 0 and not s["drag"], s),
        check("widget: Overwatch tracks an aircraft (selected, trail)", s["target"] and s["sel"] == s["target"], s),
        w.widget_win.grab().save(f"{SHOTS}/w1-widget.png"))))

    def right_click():
        timer.stop()
        QTest.mouseClick(w.webview.focusProxy(), Qt.RightButton, Qt.NoModifier, QPoint(160, 160))
        QTest.qWait(300)
        menu = app.activePopupWidget()
        names = [a.text() for a in menu.actions() if a.text()] if menu else None
        if menu:
            menu.close()
        timer.start()
        wjs(lambda s: check("widget: a right-click opens its menu, the page gets no click (no new pin)",
                            names == ["Only on alerts", "Open full window", "Quit"] and s["pin"] == list(w.settings.overwatch_pin),
                            (names, s["pin"])))
    at(8, right_click)
    at(13, lambda: wjs(lambda s: check("widget: the view stays put across polls (no following, no zoom)",
                                       (s["zoom"], s["centre"]) == ctx["view"] or (abs(s["zoom"] - ctx["view"][0]) < 1e-9
                                                                                  and s["centre"] < 1), (s["zoom"], ctx["view"]))))

    def ctrl_m():
        w.widget_win.activateWindow()
        QTest.keyClick(w.widget_win, Qt.Key_M, Qt.ControlModifier)
    at(13.5, ctrl_m)
    at(14, lambda: (check("widget: Ctrl+M → passive: the headset icon instead of the widget",
                          w.settings.widget_passive and w.icon_win.isVisible() and not w.widget_win.isVisible()),
                    w.icon_win.grab().save(f"{SHOTS}/w2-icon.png")))

    def supersonic():  # a trigger in the circle, as one poll; the next mock poll no longer has it
        pin = w.settings.overwatch_pin
        w._deliver([dict(ctx["template"], hex="f0000a", callsign="FAST1", lat=pin[0] + 0.02, lon=pin[1],
                         mach=1.3, seen_s=0.0)])
        # checked at once: the next mock poll (any moment now) no longer has it
        check("widget: an Overwatch trigger in the circle pops the widget up",
              w.widget_win.isVisible() and not w.icon_win.isVisible() and w.alerts == {"f0000a"}, w.alerts)
    at(15, supersonic)
    at(16, lambda: wjs(lambda s: (check("widget: the pop-up tracks the trigger aircraft",
                                        s["target"] == "f0000a" and s["sel"] == "f0000a", s), w.widget_win.grab().save(f"{SHOTS}/w3-alert.png"))))
    at(27, lambda: check("widget: back to the icon ~5 s after the trigger left",
                         w.icon_win.isVisible() and not w.widget_win.isVisible() and not w.alerts,
                         (w.alerts, w.hide_timer.isActive())))
    at(27.5, lambda: w.passive_action.trigger())  # always on again
    at(28, lambda: check("widget: always-on shows the widget again", w.widget_win.isVisible()
                         and not w.icon_win.isVisible() and not w.settings.widget_passive))
    at(28.5, ctrl_w)
    at(30, lambda: wjs(lambda s: (
        check("widget: Ctrl+W again restores the full window and the map's controls",
              w.isVisible() and w.toolbar.isVisible() and w.webview.window() is w
              and not (w.widget_win.isVisible() or w.icon_win.isVisible()) and not w.settings.widget_on
              and not s["widget"] and s["snap"] == 1 and s["drag"] and s["zoom"] == round(s["zoom"])
              and s["zoomButtons"] and s["size"][0] > 1000, s),
        shot("w4-full"))))
    END = 30.5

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
    # Tiles that failed while offline: Leaflet never asks for them again by itself.
    at(44, lambda: js("""const t = [...document.querySelectorAll('.leaflet-tile')];
                         t.forEach((i) => { i.dataset.failed = 1; i.dispatchEvent(new Event('error')); });
                         return t.length;""", lambda n: ctx.update(tiles=n)))
    ctx_recover = {}

    def poll_recover():
        if w.error is None and w.last_update and time.monotonic() - T0 > 45:
            ctx_recover.setdefault("t", time.monotonic() - T0)
    rec = QTimer(interval=500, timeout=poll_recover)
    rec.start()
    at(100, lambda: state(lambda s: (
        check("recovers without restart", w.error is None and s["stale"] == 0 and s["notice"] is None,
              f"recovered at {ctx_recover.get('t')} s; {s}"),
        shot("5-recovered"),
        js("""return [document.querySelectorAll('.leaflet-tile').length,
                      document.querySelectorAll('.leaflet-tile[data-failed]').length];""",
           lambda r: check("failed map tiles are loaded again", ctx["tiles"] and r[0] and not r[1],
                           f"{ctx['tiles']} failed; now [tiles, still failed] = {r}")))))
    END = 101

# ------------------------------------------------------------------ perf (2000 aircraft)
elif mode in ("perf", "perf-radar"):
    if mode == "perf-radar":  # RADAR_BG=black for the black scope (default: dark map)
        import os
        w.settings.radar_background = os.environ.get("RADAR_BG", "dark")
        at(1, lambda: w.radar_action.setChecked(True))
    at(1, lambda: None)
    at(3, lambda: js("App._debug().map.setView([50.04, 8.56], 6); return 1", lambda _: None))
    at(12, lambda: state(lambda s: (log("perf state", s), check("~2000 aircraft loaded",
                                                                  s["count"] > 1800, s["count"]),
                                    shot(f"6-2000-aircraft-{mode}"))))
    PAN_JS = """
      const m = App._debug().map; window.__frames = []; let last = performance.now(), i = 0;
      function f(now) { window.__frames.push(now - last); last = now;
        if (i++ < 120) { m.panBy([i % 40 < 20 ? 25 : -25, 8], {animate: false}); requestAnimationFrame(f); } }
      requestAnimationFrame(f); return 1;"""
    at(13, lambda: js(PAN_JS, lambda _: None))
    at(22, lambda: js("""const f = window.__frames.slice(1); f.sort((a,b)=>a-b);
                         const raw = window.__frames.slice(1), worst = raw.indexOf(f[f.length-1]);
                         return {n: f.length, max: f[f.length-1], p95: f[Math.floor(f.length*.95)], worst,
                                 median: f[f.length>>1]};""",
                      lambda r: (log("pan frame times (ms)", r),
                                 check("no frame > 200 ms while panning", r and r["max"] < 200, r))))
    UPD_JS = """
      const st = App._debug().store; const ac = [...st.values()].map(e => Object.assign({}, e.d,
          {lat: e.d.lat + 0.01, track_deg: (e.d.track_deg || 0) + 7, alt_ft: (e.d.alt_ft || 0) + 900}));
      const t = performance.now(); App.update({aircraft: ac, source: 'x', merge: true});
      return {n: ac.length, ms: performance.now() - t};"""
    if mode == "perf-radar":
        at(22.5, lambda: js("const S = App._debug().Scope; S.redraw(); return 1", lambda _: None))
        at(22.8, lambda: js("return App._debug().Scope.lastMs()", lambda ms: (
            log("scope canvas draw (ms)", ms), check("scope canvas draw < 50 ms", ms < 50, ms))))
    at(23, lambda: js(UPD_JS, lambda r: (log("App.update", r),
                                         check("update of all markers < 200 ms", r["ms"] < 200, r))))
    END = 25

# ------------------------------------------------------------------ radar look
elif mode == "radar":
    ctx = {}
    LOOK_JS = """
      const d = App._debug(), st = [...d.store.values()], cl = document.body.classList;
      return {n: st.length, rt: st.filter(e => e.el.classList.contains('rt')).length,
              svg: st.filter(e => e.el.querySelector('svg')).length,
              radar: cl.contains('radar'), black: cl.contains('bg-black'), dark: cl.contains('bg-dark'),
              clear: cl.contains('bg-clear'), mapBg: getComputedStyle(d.map.getContainer()).backgroundColor,
              tiles: d.map.hasLayer(d.tiles), tileImgs: document.querySelectorAll('.leaflet-tile').length,
              coast: d.Scope.loaded(), attrib: document.querySelector('.leaflet-control-attribution').textContent,
              style: App.stats().style};"""

    def look(cb):
        js(LOOK_JS, cb)

    PICK_JS = """
      const d = App._debug(), b = d.map.getBounds();
      for (const [h, e] of d.store) if (!e.d.on_ground && !e.d.emergency && e.d.callsign && e.d.gs_kt > 150
          && e.d.alt_ft > 5000 && e.leadPx > 15 && e.leadPx < 100 && b.contains([e.d.lat, e.d.lon]))
        return {hex: h, lead: e.leadPx, db: [...e.el.querySelectorAll('.db div')].map(x => x.textContent),
                cs: e.d.callsign, alt: e.d.alt_ft, gs: e.d.gs_kt, lat: e.d.lat,
                h: parseFloat(e.el.querySelector('.lead').style.height)};
      return null;"""

    at(4, lambda: w.radar_action.setChecked(True))
    at(5, lambda: look(lambda r: (
        check("toolbar toggle switches to radar look and saves it",
              r["radar"] and r["dark"] and r["style"] == "radar" and w.settings.style == "radar", r),
        check("all markers are radar targets", r["n"] > 100 and r["rt"] == r["n"] and r["svg"] == 0, r),
        check("dark map keeps the tiles", r["tiles"], r),
        check("radar: toolbar and status bar dark", all("QStatusBar" in b.styleSheet()
                                                        for b in (w.toolbar, w.statusBar())), None))))
    at(5.5, lambda: js(PICK_JS, lambda r: (
        log("radar target", r), ctx.update(t=r),
        check("leader line drawn", r and r["h"] == r["lead"] > 0, r),
        check("data block: callsign / altitude in 100 ft / speed",
              r and r["db"][0] == r["cs"] and r["db"][1].startswith(f"{round(r['alt'] / 100):03d}")
              and r["db"][1].endswith(str(round(r["gs"]))), r))))
    at(6, lambda: js("const m = App._debug().map; m.setZoom(m.getZoom() + 1, {animate: false}); return 1",
                     lambda _: None))
    at(7, lambda: js(f"""const e = App._debug().store.get({json.dumps(ctx["t"]["hex"]) if ctx.get("t") else "null"});
                         return e ? {{lead: e.leadPx, gs: e.d.gs_kt}} : null;""",
                     lambda r: check("leader length doubles per zoom step",
                                     r and 1.8 <= r["lead"] / ctx["t"]["lead"] * ctx["t"]["gs"] / r["gs"] <= 2.2,
                                     (ctx["t"]["lead"], r))) if ctx.get("t") else check("target picked", False))
    at(8, lambda: js(f"""const e = App._debug().store.get({json.dumps(ctx["t"]["hex"])});
                         e.marker.fire('click'); return 1""", lambda _: None) if ctx.get("t") else None)
    at(9, lambda: state(lambda s: (
        check("select works in radar look (panel + trail)", s["sel"] == ctx["t"]["hex"] and s["panel"]
              and s["trail"] >= 2, s), shot("radar-1-dark-selected"))))
    at(9.3, lambda: js("""const td = document.querySelector('#p-fields td'), cs = getComputedStyle(td);
        return {color: cs.color, font: cs.fontFamily, loaded: document.fonts.check('12px "JetBrains Mono"'),
                centre: App._debug().Scope.centre()};""", lambda r: (
        check("panel: white JetBrains Mono text, font loaded from the app", r["color"] == "rgb(255, 255, 255)"
              and "JetBrains Mono" in r["font"] and r["loaded"], r),
        check("range rings centred on the nearest ACC (Langen near Frankfurt)",
              r["centre"] and r["centre"]["name"] == "LANGEN ACC", r["centre"]))))
    at(10, lambda: js("App._debug().map.setZoom(6, {animate: false}); return 1", lambda _: None))
    at(11.5, lambda: js("""const d = App._debug(); let shown = 0, hidden = 0, sel = null;
        for (const e of d.store.values()) {
          const vis = getComputedStyle(e.el.querySelector('.db')).display !== 'none';
          if (e.el.classList.contains('sel')) sel = vis;
          else if (!e.d.emergency) vis ? shown++ : hidden++;
        }
        return {shown, hidden, sel};""", lambda r: (
        check("zoomed out: data blocks hidden except selected", r["shown"] == 0 and r["hidden"] > 50
              and r["sel"] is True, r), shot("radar-2-zoom6"))))
    at(12, lambda: (setattr(w.settings, "radar_background", "black"), w._apply_display(),
                    js("App._debug().map.setZoom(8, {animate: false}); return 1", lambda _: None)))
    at(14, lambda: look(lambda r: (
        check("black scope: no tile layer, no tiles in the page", r["black"] and not r["tiles"]
              and r["tileImgs"] == 0, r),
        check("black scope: coastlines loaded and credited", r["coast"] and "Natural Earth" in r["attrib"]
              and "OpenStreetMap" not in r["attrib"], r["attrib"]),
        shot("radar-3-black"))))
    at(14.5, lambda: js("""const c = App._debug().Scope.canvas(), x = c.getContext('2d');
        const px = x.getImageData(0, 0, c.width, c.height).data; let lit = 0;
        for (let i = 3; i < px.length; i += 16) if (px[i] > 0) lit++;
        return lit;""", lambda n: check("scope canvas draws rings/coast/dots", n > 500, n)))
    at(14.7, lambda: js("App._debug().map.setView([35.0, 100.0], 7, {animate: false}); return 1", lambda _: None))
    at(15.5, lambda: js("return App._debug().Scope.centre()",
                        lambda c: check("no ACC within 800 nm (central Asia): no rings", c is None, c)))
    at(15.6, lambda: js("App._debug().map.setView([47.6, 8.0], 8, {animate: false}); return 1", lambda _: None))
    at(16.2, lambda: js("return App._debug().Scope.centre()",
                        lambda c: (check("centre switches while panning (Zurich area)",
                                         c and c["name"] == "ZURICH ACC", c), shot("radar-3b-zurich"))))
    at(16.4, lambda: js("App.deselect(); App._debug().map.setView([50.04, 8.56], 8, {animate: false}); "
                        "return App.stats().selected", lambda s: check("deselect", s is None)))
    at(17, lambda: w.radar_action.setChecked(False))
    at(18, lambda: look(lambda r: (
        check("back to map look: silhouettes and tiles restored", not r["radar"] and r["rt"] == 0
              and r["svg"] == r["n"] and r["tiles"] and w.settings.style == "map", r),
        check("map look: toolbar chrome light again", "QStatusBar" not in w.toolbar.styleSheet(), None),
        shot("radar-4-map-again"))))
    at(18.5, lambda: js("""const c = App._debug().Scope.canvas(), x = c.getContext('2d');
        const px = x.getImageData(0, 0, c.width, c.height).data; let lit = 0;
        for (let i = 3; i < px.length; i += 16) if (px[i] > 0) lit++;
        return lit;""", lambda n: check("scope canvas empty in map look", n == 0, n)))
    # Transparent background: the window gets its alpha channel only at start (MainWindow), so
    # until a restart the page shows the black scope; see_through = True stands in for the restart.
    at(19, lambda: (setattr(w.settings, "radar_background", "transparent"), w.radar_action.setChecked(True)))
    at(19.7, lambda: look(lambda r: check("transparent before a restart: black scope", r["black"]
                                         and not r["clear"] and not r["tiles"], r)))
    at(20, lambda: (setattr(w, "see_through", True), w._apply_display()))
    at(20.7, lambda: look(lambda r: (
        check("transparent scope: clear map, coastlines, no tiles", r["clear"] and not r["black"]
              and r["mapBg"] == "rgba(0, 0, 0, 0)" and not r["tiles"] and r["tileImgs"] == 0
              and r["coast"] and "Natural Earth" in r["attrib"], r),
        shot("radar-5-transparent"))))
    at(21, lambda: w.radar_action.setChecked(False))
    at(21.5, lambda: check("translucent window, map look: chrome keeps a background",
                           "palette(window)" in w.statusBar().styleSheet(), w.statusBar().styleSheet()))
    END = 22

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
    at(23, lambda: js("""const r = {}; for (const tr of document.querySelectorAll('#p-fields tr:not(.sec)'))
                           r[tr.cells[0].textContent] = tr.cells[1].textContent;
                         return {fp: r['Flight path'], trail: App._debug().trailCount};""",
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
    at(6.8, lambda: js("return document.getElementById('p-photo').hidden",
                       lambda h: check("photos off by default (no photo slot, no lookup)",
                                       h and not w.photo_providers, h)))
    PHOTO = {"photo": {"src": "data:image/png;base64,iVBORw0KGgo=", "link": "javascript:window.__pwned=3",
                       "photographer": XSS, "source": XSS}, "error": None, "source": XSS}
    PHOTO2 = dict(PHOTO, photo=dict(PHOTO["photo"], link="https://airport-data.com/x"))
    at(6.85, lambda: js(f"App.setPhoto('abcdef', {json.dumps(PHOTO)}); return 1", lambda _: None))
    at(6.9, lambda: js("""const b = document.getElementById('p-photo'), a = b.querySelector('a');
        return {shown: !b.hidden, img: !b.querySelector('img').hidden, href: a.getAttribute('href')};""",
                       lambda r: check("photo with a javascript: link is not shown", r["shown"]
                                       and not r["img"] and r["href"] is None, r)))
    at(6.95, lambda: js(f"App.setPhoto('abcdef', {json.dumps(PHOTO2)}); return 1", lambda _: None))
    at(7, lambda: js("""const p = document.getElementById('panel');
        return {imgs: [...p.querySelectorAll('img')].filter((i) => !i.closest('#p-photo')).length, scripts: p.querySelectorAll('script').length,
                pwned: window.__pwned || null, shown: p.textContent.includes('<img src=x'),
                tooltips: [...document.querySelectorAll('.leaflet-tooltip img, .leaflet-tooltip script')].length};""",
                     lambda r: (check("hostile API text is shown as text, never as HTML",
                                      r["imgs"] == 0 and r["scripts"] == 0 and r["tooltips"] == 0
                                      and r["pwned"] is None and r["shown"], r), shot("sec-xss"))))
    at(7.1, lambda: js("""const b = document.getElementById('p-photo');
        return {els: b.querySelectorAll('*').length, text: b.textContent.includes('<img src=x'),
                href: b.querySelector('a').href};""",
                       lambda r: check("hostile photographer/source shown as text", r["els"] == 4
                                       and r["text"] and r["href"] == "https://airport-data.com/x", r)))
    at(7.3, lambda: js("App.setStyle({style: 'radar'}); return 1", lambda _: None))
    at(7.6, lambda: js("""const el = App._debug().store.get('abcdef').el;
        return {imgs: el.querySelectorAll('img, script').length, pwned: window.__pwned || null,
                shown: el.querySelector('.db').textContent.includes('<img src=x')};""",
                       lambda r: check("hostile text in radar data block shown as text",
                                       r["imgs"] == 0 and r["pwned"] is None and r["shown"], r)))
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


# ------------------------------------------------------------------ readme (screenshots only)
if mode == "readme":
    from PySide6.QtGui import QBrush, QImage, QPainter

    from squawk.sources.routes import MockRoutes
    ctx = {}

    def hero():
        # a routed airliner on a wide mock orbit (its trail is a gentle arc), left of the panel
        mr = MockRoutes()
        cands = [t.base["hex"] for t in sorted(w.source.tracks, key=lambda t: -t.r)
                 if not t.base["on_ground"] and (t.base.get("alt_ft") or 0) > 20000
                 and mr.fetch(t.base.get("callsign") or "")]
        js(f"""const d = App._debug(), m = d.map;
               for (const h of {json.dumps(cands)}) {{ const e = d.store.get(h); if (!e) continue;
                 const p = m.latLngToContainerPoint([e.d.lat, e.d.lon]);
                 if (p.x > 250 && p.x < 800 && p.y > 150 && p.y < 600) {{ App.select(h); return h; }} }}
               return null;""", lambda h: (ctx.update(hex=h), log("hero", h)))

    def round_shot(name):
        """The 720×720 window cut to the circle the round screen shows, corners transparent."""
        src = w.grab().toImage()
        out = QImage(src.size(), QImage.Format_ARGB32)
        out.fill(0)
        p = QPainter(out)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(src))
        p.drawEllipse(out.rect())
        p.end()
        out.save(f"{SHOTS}/{name}.png")

    def overwatch():
        # pin on an airliner well away from FRA, so the pick isn't a plane parked at the airport
        from squawk.sources.base import distance_nm
        a = next(a for a in w.known.values() if not a["on_ground"] and (a.get("alt_ft") or 0) > 8000
                 and 35 < distance_nm(50.04, 8.56, a["lat"], a["lon"]) < 60)
        w.radar_action.setChecked(False)
        # Centred keeps the zoom: start where the whole watch circle fits
        js(f"""const m = App._debug().map, p = L.latLng({a["lat"]}, {a["lon"]});
               m.setView(p, m.getBoundsZoom(p.toBounds(2 * {w.settings.overwatch_radius} * 1852).pad(.25)),
                         {{animate: false}}); return 1""", lambda _: None)
        w._on_overwatch_pinned(a["lat"], a["lon"])
        w._on_overwatch_centered(True)
        w.ow_action.setChecked(True)

    def round_on():
        w.radar_action.setChecked(False)
        w.settings.round_screen = True
        w._apply_display()
        w.resize(720, 720)

    def scope_on():
        w._leave_round()
        w.resize(1280, 800)
        w.settings.radar_background = "black"
        w.radar_action.setChecked(True)

    at(5, hero)
    at(9, lambda: w.grab().save(f"{SHOTS}/map.jpg", None, 90))
    # the details as a bottom bar: the lower half of the window (the radar switch below resets it)
    at(9.2, lambda: js("App.setStyle({details: 'bar'}); return 1", lambda _: None))
    at(9.6, lambda: w.grab().toImage().copy(0, 360, 1280, 440).save(f"{SHOTS}/bar.jpg", None, 90))
    at(9.8, lambda: w.radar_action.setChecked(True))
    at(11.3, lambda: shot("radar"))
    at(11.5, round_on)
    # select again after the resize, so the round layout places it above the details band
    at(12.5, lambda: js(f"App.deselect(); App.select({json.dumps(ctx['hex'])}); return 1", lambda _: None))
    at(15, lambda: round_shot("round"))
    at(15.5, scope_on)
    at(16.5, lambda: js("App.deselect(); App._debug().map.setView([50.9, 6.6], 8, {animate: false}); return 1",
                        lambda _: None))
    at(19, lambda: shot("scope"))
    at(19.5, overwatch)
    at(23, lambda: w.grab().save(f"{SHOTS}/overwatch.jpg", None, 90))
    END = 23.5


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
