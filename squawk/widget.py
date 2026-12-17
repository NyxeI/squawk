# SPDX-License-Identifier: GPL-3.0-only
"""Desktop widget: the Overwatch watch circle in a small window in the screen corner, and the
headset icon that stands in for it in passive mode until an Overwatch trigger shows up."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QIcon, QPainter, QPen, QRegion
from PySide6.QtWidgets import QVBoxLayout, QWidget

from squawk.dialog import INK, RULE, TOKENS

HEADSET = Path(__file__).resolve().parent / "icons" / "headset.svg"
MARGIN = 20  # px from the screen edges


def wayland() -> bool:
    return QGuiApplication.platformName().startswith("wayland")


class Floating(QWidget):
    """Frameless and always on top. Left drag moves it, right click asks for the menu. On
    Wayland the compositor places it (a window rule matching the title); elsewhere it goes where
    the user last dragged it, else to corner()."""
    menuRequested = Signal(QPoint)  # global position of the click
    closed = Signal()  # closed by the user (window manager), not by Squawk

    def __init__(self, title: str, key: str, settings, size: int):
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        # Translucency only works if set before the window is first shown (Hyprland, Qt 6.12)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)  # a pop-up must not take the keyboard
        self.setWindowTitle(title)
        self.key, self.settings = key, settings
        self.setFixedSize(size, size)

    def corner(self, screen) -> QPoint:
        raise NotImplementedError

    def show_placed(self):
        if not self.isVisible():
            pos = self.settings.window_pos(self.key)
            pos = QPoint(*pos) if pos else None
            if pos is None or QGuiApplication.screenAt(pos) is None:  # never saved, or monitor gone
                pos = self.corner(self.screen().availableGeometry())
            self.move(pos)
        self.show()

    def press(self, e) -> bool:
        if e.button() == Qt.LeftButton:
            self.windowHandle().startSystemMove()
        elif e.button() == Qt.RightButton:
            self.menuRequested.emit(e.globalPosition().toPoint())
        return True

    def mousePressEvent(self, e):
        self.press(e)

    def eventFilter(self, _obj, e):
        """On the web view's input widget while it is inside: the page gets no clicks, so it
        can't place the pin or select; presses move the window or open the menu. (A filter on
        the whole application crashed PySide 6.12 on QtQuick hover events.)"""
        if e.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick):
            return self.press(e)
        return False

    def moveEvent(self, e):
        if self.isVisible() and not wayland():  # Wayland reports no position
            self.settings.set_window_pos(self.key, self.x(), self.y())

    def closeEvent(self, e):
        if e.spontaneous():  # e.g. Super+Q; Squawk's own quit closes windows too
            self.closed.emit()


class WidgetWindow(Floating):
    """Holds the map page while Squawk runs as a widget."""

    def __init__(self, settings):
        super().__init__("Squawk widget", "widget", settings, settings.widget_size)
        QVBoxLayout(self).setContentsMargins(0, 0, 0, 0)

    def corner(self, a) -> QPoint:
        return QPoint(a.right() + 1 - self.width() - MARGIN, a.bottom() + 1 - self.height() - MARGIN)


class IconWindow(Floating):
    """Passive mode: a headset at the screen edge (ATC theme). Clicking it gives Squawk the
    focus, so Ctrl+M and Ctrl+W work."""

    def __init__(self, settings):
        super().__init__("Squawk icon", "icon", settings, 44)
        self.setToolTip("Squawk widget: shows up for Overwatch's Track first aircraft (Ctrl+M: always)")
        self.setMask(QRegion(self.rect(), QRegion.Ellipse))  # a round button: the corners aren't part of it
        self.icon = QIcon(str(HEADSET))

    def corner(self, a) -> QPoint:
        return QPoint(a.right() + 1 - self.width() - 8, a.center().y() - self.height() // 2)

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(TOKENS[RULE]), 1.5))
        p.setBrush(QColor(TOKENS[INK]))
        p.drawEllipse(self.rect().adjusted(1, 1, -1, -1))
        self.icon.paint(p, self.rect().adjusted(10, 10, -10, -10))
