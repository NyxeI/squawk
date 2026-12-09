# SPDX-License-Identifier: GPL-3.0-only
"""Zoomed-out views: thinning a world snapshot to one aircraft per screen cell."""
import pytest

pytest.importorskip("PySide6.QtWidgets")
from squawk.app import thin_world  # noqa: E402


def ac(hex_, lat, lon, ground=False, emergency=False):
    return {"hex": hex_, "lat": lat, "lon": lon, "on_ground": ground, "emergency": emergency,
            "seen_s": 1.0}


EUROPE = {"zoom": 4, "bounds": [35.0, -20.0, 65.0, 40.0]}


def hexes(out):
    return sorted(a["hex"] for a in out)


def test_one_per_cell_stable_pick():
    near = [ac(f"{i:06x}", 50.0 + i * 0.01, 8.0) for i in range(10)]  # all in one 40 px cell
    far = ac("aaaaaa", 40.0, 20.0)
    out = thin_world(near + [far], EUROPE)
    assert len(out) == 2 and "aaaaaa" in hexes(out)
    # same pick whatever the order and wherever the view sits
    shifted = dict(EUROPE, bounds=[30.0, -30.0, 60.0, 30.0])
    assert hexes(thin_world(near[::-1] + [far], shifted)) == hexes(out)


def test_zoom_in_shows_more():
    near = [ac(f"{i:06x}", 50.0 + i * 0.2, 8.0) for i in range(10)]
    assert len(thin_world(near, EUROPE)) < len(thin_world(near, dict(EUROPE, zoom=8)))


def test_ground_and_outside_dropped_emergency_and_selected_kept():
    out = thin_world([ac("000001", 50, 8, ground=True), ac("000002", 10, 8),
                      ac("000003", 50, 8.01, emergency=True), ac("000004", 50, 8.02),
                      ac("000005", -30, 150)], EUROPE, keep={"000005"})
    assert hexes(out) == ["000003", "000004", "000005"]


def test_bounds_across_date_line_and_whole_world():
    pacific = {"zoom": 4, "bounds": [-40.0, 160.0, 10.0, 200.0]}  # east past +180
    out = thin_world([ac("000001", -17, -178), ac("000002", -17, 150)], pacific)
    assert hexes(out) == ["000001"]
    world = {"zoom": 2, "bounds": [-85.0, -400.0, 85.0, 300.0]}  # several world copies
    assert len(thin_world([ac("000001", 0, 179), ac("000002", 0, -100)], world)) == 2


def test_age_added_to_seen():
    a = ac("000001", 50, 8)
    assert thin_world([a], EUROPE, age=40)[0]["seen_s"] == 41.0
    assert a["seen_s"] == 1.0  # the cached snapshot itself stays as fetched
