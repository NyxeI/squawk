# SPDX-License-Identifier: GPL-3.0-only
"""The Settings window and the Qt styling it shares with the round-screen menu and toolbar."""
from __future__ import annotations

import functools
import logging
import sys
from pathlib import Path

from PySide6.QtCore import (QEasingCurve, QParallelAnimationGroup, QPoint, QPropertyAnimation,
                            QRect, Qt)
from PySide6.QtGui import QFontDatabase, QIcon
from PySide6.QtWidgets import (QAbstractSpinBox, QCheckBox, QComboBox, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFormLayout, QFrame, QGraphicsOpacityEffect,
                               QGridLayout, QLabel, QLineEdit, QScrollArea, QScroller, QSizePolicy,
                               QSpinBox, QTabBar, QTabWidget, QVBoxLayout, QWidget)

from squawk.settings import OW_MAX_INNER, Settings
from squawk.sources.base import validate_proxy

log = logging.getLogger("squawk")
WEB = Path(__file__).resolve().parent.parent / "web"
ARROWS = Path(__file__).resolve().parent / "icons"  # spinbox/combo chevrons: QSS takes no data: URLs


# Colour tokens shared with web/style.css (details panel, overlays). Grayscale in both looks:
# colour on screen belongs to the map and the scope, not to the controls.
INK, RULE, TEXT, ACCENT, ALERT, RAISE, MID = range(7)
TOKENS = ("#0b0c0d", "#3a3d40", "#ffffff", "#ffffff", "#ff4a4a", "#26292c", "#9aa1a8")


@functools.cache
def mono_family() -> str:
    """The panel's JetBrains Mono (bundled as WOFF2); the system monospace where Qt can't read it."""
    fams = [f for n in ("Regular", "Bold")
            for f in QFontDatabase.applicationFontFamilies(
                QFontDatabase.addApplicationFont(str(WEB / "fonts" / f"JetBrainsMono-{n}.woff2")))]
    if not fams:
        log.debug("JetBrains Mono not loadable here, using the system monospace")
        return QFontDatabase.systemFont(QFontDatabase.FixedFont).family()
    return fams[0]


def overlay_style(w: QWidget, px: int = 12):
    """Settings dialog and the round-screen menu: same look as the page's overlays."""
    t = TOKENS
    for lab in w.findChildren(QLabel):  # rich-text links ignore QSS colours
        lab.setText(lab.text().replace("<a href", f"<a style='color: {t[TEXT]}' href"))
    # The font as QSS, not setFont(): only QSS reaches pop-ups (submenus, combo box lists).
    w.setStyleSheet(w.styleSheet() + _qss(t) + f"""
        QWidget {{ font: {px}px "{mono_family()}"; }}
        QDialog, QMenu, QScrollArea, QScrollArea > QWidget > QWidget {{ background: {t[INK]}; }}
        QMenu {{ border: 1px solid {t[RULE]}; }}
        QMenu::item:selected {{ background: {t[RAISE]}; }}
        QLabel[note="true"] {{ color: {t[MID]}; }}
        QCheckBox:focus {{ background: {t[RAISE]}; }}
        QTabWidget::pane {{ border: none; border-top: 1px solid {t[RULE]}; }}
        QTabBar::tab {{ background: transparent; color: {t[MID]}; padding: 6px 12px 5px;
                        border: none; border-bottom: 2px solid transparent; }}
        QTabBar::tab:hover, QTabBar::tab:selected {{ color: {t[TEXT]}; }}
        QTabBar::tab:focus {{ background: {t[RAISE]}; }}""")


def _qss(t) -> str:
    """Colours as QSS: once a widget has a stylesheet, Qt ignores palettes set on its parents."""
    return f"""
        QWidget {{ color: {t[TEXT]}; selection-background-color: {t[ACCENT]};
                   selection-color: {t[INK]}; }}
        QLabel, QCheckBox {{ background: transparent; }}
        QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPushButton {{
            background: {t[INK]}; border: 1px solid {t[RULE]}; border-radius: 0; padding: 2px 5px; }}
        QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus,
        QPushButton:hover, QPushButton:focus {{ border-color: {t[TEXT]}; }}
        QPushButton:default {{ border-color: {t[ACCENT]}; }}
        /* A plain list, painted opaque down to its window: desktop styles (Kvantum, Breeze) draw
           menu-like combo pop-ups in their own colours, translucent and blurred. */
        QComboBox {{ combobox-popup: 0; }}
        QComboBoxPrivateContainer {{ background: {t[INK]}; border: 1px solid {t[RULE]}; }}
        QComboBox QAbstractItemView {{ background: {t[INK]}; border: none; outline: none;
            selection-background-color: {t[RAISE]}; selection-color: {t[TEXT]}; }}
        QComboBox QAbstractItemView::item {{ padding: 4px 6px; }}
        QComboBox QAbstractItemView::item:selected {{ background: {t[RAISE]}; color: {t[TEXT]}; }}
        QAbstractSpinBox {{ padding-right: 18px; }}
        QAbstractSpinBox, QComboBox {{ max-height: 18px; }}  /* content box: 24 px like a line edit */
        QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ width: 16px; border: none;
            border-left: 1px solid {t[RULE]}; subcontrol-origin: border; }}
        QAbstractSpinBox::up-button {{ subcontrol-position: top right; }}
        QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; }}
        QAbstractSpinBox::up-arrow {{ image: url({(ARROWS / "up.svg").as_posix()}); width: 8px; }}
        QAbstractSpinBox::down-arrow, QComboBox::down-arrow {{
            image: url({(ARROWS / "down.svg").as_posix()}); width: 8px; }}
        QComboBox::drop-down {{ border: none; width: 18px; }}
        QCheckBox::indicator {{ width: 11px; height: 11px; border: 1px solid {t[TEXT]};
                                background: {t[INK]}; }}
        QCheckBox::indicator:checked {{ background: {t[ACCENT]}; border-color: {t[ACCENT]}; }}
        QCheckBox::indicator:disabled {{ border-color: {t[RULE]}; }}
        QScrollBar:vertical {{ background: {t[INK]}; width: 10px; margin: 0; }}
        QScrollBar::handle:vertical {{ background: {t[RULE]}; min-height: 24px; }}
        QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
            height: 0; background: none; }}

        QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled, QLabel:disabled,
        QCheckBox:disabled {{ color: {t[RULE]}; }}"""


def chrome_qss(radar: bool) -> str:
    """Toolbar: a clear on-state for Radar view / Overwatch; in radar view also the dark chrome.
    The on-state names both colours, so a light or dark desktop theme can't make it unreadable."""
    t = TOKENS
    qss = f"""QToolButton {{ border: 1px solid transparent; padding: 3px 7px; }}
              QToolButton:hover {{ border-color: {t[RULE]}; }}
              QToolButton:checked {{ border-color: {t[MID]}; background: {t[RULE]}; color: {t[TEXT]}; }}"""
    if radar:
        qss += _qss(t) + f"""QToolBar, QStatusBar {{ background: {t[INK]}; border: none; }}
                   QToolBar {{ border-bottom: 1px solid {t[RULE]}; }}
                   QStatusBar {{ border-top: 1px solid {t[RULE]}; }}"""
    return qss


MOTION_MS = 220  # = the move duration in web/style.css ("motion" section)


def _ease(target, prop: bytes, start, end, ms: int) -> QPropertyAnimation:
    return QPropertyAnimation(target, prop, startValue=start, endValue=end, duration=ms,
                              easingCurve=QEasingCurve.OutCubic)


class _TabBar(QTabBar):
    """The selected tab's underline (the 2 px border slot from overlay_style) glides to the new tab."""

    def __init__(self, ms: int):
        super().__init__()
        self.setDrawBase(False)  # as on QTabWidget's own bar; with it, a line ran along the top
        self.ms = ms
        self.line = QFrame(self)
        self.line.setStyleSheet(f"background: {TOKENS[TEXT]}")
        self.anim = None
        self.currentChanged.connect(self._glide)

    def target(self) -> QRect:
        r = self.tabRect(self.currentIndex())
        return QRect(r.left(), r.bottom() - 1, r.width(), 2)

    def _glide(self):
        if self.anim:
            self.anim.stop()
        self.anim = _ease(self.line, b"geometry", self.line.geometry(), self.target(), self.ms)
        self.anim.start()

    def resizeEvent(self, e):  # the tabs moved (window resized, font set): follow at once
        super().resizeEvent(e)
        if self.anim:
            self.anim.stop()
        self.line.setGeometry(self.target())


class SettingsDialog(QDialog):
    def __init__(self, settings: Settings, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Squawk settings")
        self.ms = MOTION_MS if settings.animations else 0
        self.tabs = QTabWidget()
        self.tabs.setTabBar(_TabBar(self.ms))
        outer = QVBoxLayout(self)
        outer.addWidget(self.tabs)

        def page(title):
            # Each tab scrolls on its own: on a 480 px round screen, Overwatch is taller than that.
            body = QWidget()
            form = QFormLayout(body)
            form.setContentsMargins(2, 14, 14, 8)  # right: keeps the controls clear of the scrollbar
            form.setHorizontalSpacing(16)
            form.setVerticalSpacing(12)
            form.setLabelAlignment(Qt.AlignLeft | Qt.AlignTop)
            form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
            scroll = QScrollArea(widgetResizable=True, frameShape=QFrame.NoFrame)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(body)
            QScroller.grabGesture(scroll.viewport(), QScroller.TouchGesture)  # drag to scroll on touch screens
            self.tabs.addTab(scroll, title)
            return form

        def note(text):  # the "why" under a control, dimmed by overlay_style()
            lab = QLabel(text, wordWrap=True, openExternalLinks=True)
            lab.setProperty("note", True)
            return lab

        def with_note(widget, text):
            box = QWidget()
            v = QVBoxLayout(box)
            v.setContentsMargins(0, 0, 0, 0)
            v.setSpacing(3)
            v.addWidget(widget)
            v.addWidget(note(text))
            return box

        def grid():
            box = QWidget()
            g = QGridLayout(box)
            g.setContentsMargins(0, 0, 0, 0)
            g.setHorizontalSpacing(12)
            return box, g

        # ---- Display
        form = page("Display")
        self.style = QComboBox()
        self.style.addItem("Map", "map")
        self.style.addItem("Radar scope", "radar")
        self.style.setCurrentIndex(self.style.findData(settings.style))
        form.addRow("Look", self.style)
        self.background = QComboBox()
        self.background.addItem("Dark map", "dark")
        self.background.addItem("Black (coastlines only)", "black")
        row = self.background
        if "transparent" in settings.RADAR_BACKGROUNDS:
            self.background.addItem("Transparent (coastlines only)", "transparent")
            row = with_note(self.background, "Transparent: the desktop shows through (needs a "
                            "compositor, e.g. Hyprland, KDE, GNOME); takes effect after a restart.")
        self.background.setCurrentIndex(self.background.findData(settings.radar_background))
        form.addRow("Radar background", row)
        self.rings = QCheckBox("Show", checked=settings.range_rings)
        form.addRow("Range rings", with_note(
            self.rings, "Around the nearest air traffic control centre; radar look only."))
        self.details = QComboBox()
        self.details.addItem("Side panel", "side")
        self.details.addItem("Bottom bar, full width", "bar")
        self.details.addItem("Bottom bar, floating", "float")
        self.details.setCurrentIndex(self.details.findData(settings.details))
        form.addRow("Details panel", self.details)
        self.round = QCheckBox("On", checked=settings.round_screen)
        form.addRow("Round screen", with_note(
            self.round, "No toolbar or status bar; the ☰ button opens the menu."))
        self.animations = QCheckBox("On", checked=settings.animations)
        form.addRow("Animations", with_note(
            self.animations, "Turn off on slow hardware, e.g. a Raspberry Pi."))

        # ---- Overwatch
        form = page("Overwatch")
        form.addRow(note("Ctrl+O starts Overwatch. Right-click the map to place the pin."))
        self.ow_radius = QSpinBox(suffix=" nm", minimum=1, maximum=250)
        self.ow_radius.setValue(settings.overwatch_radius)
        form.addRow("Watch radius", self.ow_radius)
        self.ow_zoom = QSpinBox(minimum=8, maximum=15)
        self.ow_zoom.setValue(settings.overwatch_zoom)
        form.addRow("Tracking zoom", self.ow_zoom)
        self.ow_centered = QCheckBox("Centred", checked=settings.overwatch_centered)
        self.ow_zoom.setEnabled(not settings.overwatch_centered)
        self.ow_centered.toggled.connect(lambda on: self.ow_zoom.setEnabled(not on))
        form.addRow("View", with_note(
            self.ow_centered, "Keep the pin centred: no zoom, no following."))
        self.ow_history = QCheckBox("Load", checked=settings.overwatch_history)
        form.addRow("Flight history", with_note(
            self.ow_history, "For the tracked aircraft; 2 adsb.lol requests per new aircraft."))
        box, g = grid()
        self.ow_triggers = {}
        for i, (key, text, tip) in enumerate((
                ("military", "Military", "Flagged as military by the data source"),
                ("fastjet", "Fast jet", "ADS-B category A6: high performance (> 5 g, > 400 kt)"),
                ("supersonic", "Supersonic", "Mach 1 or more (not reported by OpenSky)"),
                ("emergency", "Emergency", "Squawk 7500 / 7600 / 7700 or emergency status"))):
            cb = QCheckBox(text, toolTip=tip, checked=key in settings.overwatch_triggers)
            self.ow_triggers[key] = cb
            g.addWidget(cb, i // 2, i % 2)
        g.setColumnStretch(2, 1)  # two compact columns, not spread over the whole width
        form.addRow("Track first", with_note(box, "Tracked instead of the closest aircraft."))
        box, g = grid()
        g.setColumnStretch(0, 1)
        heads = [note(text) for text in ("Name", "Diameter", "Priority")]
        for col, head in enumerate(heads):
            g.addWidget(head, 0, col)
        self.ow_circles = []
        circles = settings.overwatch_circles
        for i in range(OW_MAX_INNER):
            c = circles[i] if i < len(circles) else {"name": "", "diameter_km": 1.0, "priority": False}
            name = QLineEdit(c["name"], maxLength=20, accessibleName="Name")
            diam = QDoubleSpinBox(suffix=" km", decimals=1, minimum=0.1, maximum=100.0,
                                  singleStep=0.5, value=c["diameter_km"], accessibleName="Diameter")
            prio = QCheckBox(checked=c["priority"], accessibleName="Priority")
            for col, wdg in enumerate((name, diam, prio)):
                g.addWidget(wdg, i + 1, col)
            self.ow_circles.append((name, diam, prio))
        form.addRow("Inner circles", with_note(
            box, "Listed in the Overwatch line, at any altitude. Clear a name to remove the "
                 "circle; priority circles are tracked before anything else."))
        self.ow_clear = QCheckBox("Clear the pin")
        has_pin = settings.overwatch_pin is not None
        self.ow_clear.setEnabled(has_pin)
        form.addRow("Pin", with_note(
            self.ow_clear, ("" if has_pin else "No pin placed yet. ") +
            "The pin is stored only on this computer; servers only see the usual blurred area "
            "around it."))
        self.widget_size = QSpinBox(suffix=" px", minimum=160, maximum=800, singleStep=20)
        self.widget_size.setValue(settings.widget_size)
        form.addRow("Widget size", with_note(
            self.widget_size, "Toolbar → Widget: the watch circle in a small window in the screen corner."))
        self.widget_passive = QComboBox()
        self.widget_passive.addItem("Always", False)
        self.widget_passive.addItem("Only for Track first aircraft", True)
        self.widget_passive.setCurrentIndex(self.widget_passive.findData(settings.widget_passive))
        form.addRow("Widget shows", with_note(
            self.widget_passive, "Otherwise a headset icon waits at the screen edge; the widget pops up "
                                 "while a Track first aircraft is in the watch circle. Ctrl+M switches."))

        # ---- API keys
        form = page("API keys")
        self.lolkey = QLineEdit(settings.adsblol_key, echoMode=QLineEdit.Password)
        form.addRow("adsb.lol key", with_note(
            self.lolkey, "Optional. Without a key adsb.lol allows 500 requests a day per IP. "
                         "Free keys: <a href='https://www.adsb.lol/docs/'>adsb.lol/docs</a>"))
        cid, secret = settings.opensky_credentials
        self.cid = QLineEdit(cid)
        self.secret = QLineEdit(secret, echoMode=QLineEdit.Password)
        form.addRow("OpenSky client ID", self.cid)
        form.addRow("OpenSky secret", with_note(
            self.secret, "Optional. Leave both empty to use OpenSky anonymously."))
        if settings.secrets_in_keyring:
            where = "🔒 Keys and secrets are stored in your system keyring."
        else:
            if sys.platform == "win32":
                how = "Run pip install keyring to keep them in Windows Credential Manager instead."
            else:
                how = ("Install python-keyring (or pip install keyring) to keep them in your "
                       "system keyring instead.")
            where = ("⚠ Keys and secrets are stored in <b>plain text</b> in "
                     f"{settings.q.fileName()} (readable only by you). " + how)
        form.addRow(QLabel(where, wordWrap=True))

        # ---- Privacy
        form = page("Privacy")
        self.privacy_tab = self.tabs.count() - 1
        self.proxy = QLineEdit(settings.proxy, placeholderText="socks5h://127.0.0.1:9050 (Tor)")
        form.addRow("Proxy", with_note(
            self.proxy, "Empty: connect directly. All API requests and map tiles go through the "
                        "proxy; if it is down, Squawk shows an error rather than connecting "
                        "directly. Takes effect after a restart."))
        self.photos = QComboBox()
        self.photos.addItem("Off", "off")
        self.photos.addItem("airport-data.com", "airport-data")
        self.photos.addItem("Planespotters.net", "planespotters")
        self.photos.setCurrentIndex(self.photos.findData(settings.photo_source))
        form.addRow("Aircraft photos", with_note(
            self.photos, "A photo lookup tells the provider which aircraft you selected. "
                         "Planespotters only answers apps that name a contact, so its requests "
                         "carry the project's GitHub URL; all other requests don't."))
        self.remember = QCheckBox("Remember between launches", checked=settings.remember_view)
        form.addRow("Map position", self.remember)

        # Combos and spin boxes at their own width: a 250 nm field doesn't need 500 px
        for wdg in self.findChildren(QWidget):
            if isinstance(wdg, (QComboBox, QAbstractSpinBox)):
                wdg.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.tab, self.tab_anim = 0, None
        self.tabs.currentChanged.connect(self._tab_in)  # after the pages: building them doesn't animate
        # Opens on the first field; Tab still reaches the tab bar, clicks don't leave it focused
        self.tabs.tabBar().setFocusPolicy(Qt.TabFocus)
        self.style.setFocus()
        self.error = QLabel(wordWrap=True)  # outside the tabs: a proxy error is never hidden
        self.error.setStyleSheet(f"color: {TOKENS[ALERT]}")
        self.error.hide()
        outer.addWidget(self.error)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._check_and_accept)
        bb.rejected.connect(self.reject)
        for b in bb.buttons():
            b.setIcon(QIcon())  # flat text buttons, like the page's overlays
        outer.addWidget(bb)
        self.resize(720, 720)
        overlay_style(self)
        # Labels line up with the first line of their control: checkboxes as tall as a text
        # field, and labels capped at that (in a row with a note, QFormLayout gives a label
        # 7/4 of its own height and centres the text in it).
        line = self.lolkey.sizeHint().height()  # after overlay_style(): the styled height
        for wdg in self.findChildren(QCheckBox) + heads:
            wdg.setMinimumHeight(line)
        for f in self.findChildren(QFormLayout):
            for r in range(f.rowCount()):
                if (it := f.itemAt(r, QFormLayout.LabelRole)) and it.widget():
                    it.widget().setMaximumHeight(line)

    def _tab_in(self, i: int):
        """The new tab slides 16 px in from the side it lies on and fades in."""
        step, self.tab = (16 if i > self.tab else -16), i
        if self.tab_anim:  # a quick second click: finish the last one first
            self.tab_anim.setCurrentTime(self.tab_anim.totalDuration())
        if not self.ms:
            return
        page = self.tabs.widget(i)
        fx = QGraphicsOpacityEffect(page)
        page.setGraphicsEffect(fx)
        g = self.tab_anim = QParallelAnimationGroup(self)
        g.addAnimation(_ease(fx, b"opacity", 0.0, 1.0, self.ms))
        g.addAnimation(_ease(page, b"pos", page.pos() + QPoint(step, 0), page.pos(), self.ms))

        def done():  # no effect left: text stays crisp and nothing is cached as a pixmap
            page.setGraphicsEffect(None)
            self.tab_anim = None
        g.finished.connect(done)
        g.start()

    def _check_and_accept(self):
        url = self.proxy.text().strip()
        if url:
            try:
                validate_proxy(url)
            except ValueError as e:
                self.error.setText(str(e))
                self.error.show()
                self.tabs.setCurrentIndex(self.privacy_tab)
                self.proxy.setFocus()
                return
        self.accept()

    def save(self, s: Settings):
        """Write every field to the settings; the caller syncs and applies them."""
        s.opensky_credentials = self.cid.text().strip(), self.secret.text().strip()
        s.adsblol_key = self.lolkey.text().strip()
        s.proxy = self.proxy.text().strip()
        s.remember_view = self.remember.isChecked()
        s.photo_source = self.photos.currentData()
        s.style = self.style.currentData()
        s.radar_background = self.background.currentData()
        s.range_rings = self.rings.isChecked()
        s.round_screen = self.round.isChecked()
        s.details = self.details.currentData()
        s.animations = self.animations.isChecked()
        s.overwatch_radius = self.ow_radius.value()
        s.overwatch_zoom = self.ow_zoom.value()
        s.overwatch_centered = self.ow_centered.isChecked()
        s.overwatch_history = self.ow_history.isChecked()
        s.overwatch_triggers = [k for k, cb in self.ow_triggers.items() if cb.isChecked()]
        s.widget_size = self.widget_size.value()
        s.widget_passive = self.widget_passive.currentData()
        s.overwatch_circles = [
            {"name": n.text().strip(), "diameter_km": d.value(), "priority": p.isChecked()}
            for n, d, p in self.ow_circles if n.text().strip()]
        if self.ow_clear.isChecked():
            s.overwatch_pin = None
