# SPDX-License-Identifier: GPL-3.0-only
"""Display settings: map / radar style, radar background, range rings."""
import sys

import pytest


def _settings(tmp_path):
    pytest.importorskip("PySide6.QtCore")
    from PySide6.QtCore import QSettings
    from squawk.settings import Settings
    return Settings(QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat), keyring=None)


def test_display_defaults(tmp_path):
    s = _settings(tmp_path)
    assert s.display == {"style": "map", "background": "dark", "rings": True,
                         "round": False, "motion": True, "details": "side"}


def test_display_roundtrip(tmp_path):
    s = _settings(tmp_path)
    s.style, s.radar_background, s.range_rings, s.round_screen = "radar", "black", False, True
    s.animations, s.details = False, "float"
    s.sync()
    s2 = _settings(tmp_path)
    assert s2.display == {"style": "radar", "background": "black", "rings": False, "round": True,
                          "motion": False, "details": "float"}


def test_display_invalid_values_fall_back(tmp_path):
    s = _settings(tmp_path)
    s.q.setValue("display/style", "<script>")
    s.q.setValue("display/radar_background", "neon")
    s.q.setValue("display/details", "popup")
    assert s.style == "map" and s.radar_background == "dark" and s.details == "side"
    s.style = "bogus"
    assert s.q.value("display/style") == "map"


def test_transparent_background_is_linux_only(tmp_path):
    s = _settings(tmp_path)
    s.radar_background = "transparent"
    # Windows: no window transparency with a title bar, so the stored value falls back
    assert s.radar_background == ("dark" if sys.platform == "win32" else "transparent")
