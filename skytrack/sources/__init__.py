# SPDX-License-Identifier: GPL-3.0-only
from skytrack.sources.adsbx_v2 import ADSB_FI, ADSB_LOL, AIRPLANES_LIVE, ADSBXSource
from skytrack.sources.base import Source, SourceError
from skytrack.sources.opensky import OpenSkySource

# key -> display name; order is the order in the source selector
SOURCES = {
    "adsb.lol": "adsb.lol",
    "airplanes.live": "airplanes.live",
    "adsb.fi": "adsb.fi",
    "opensky": "OpenSky",
}
DEFAULT_SOURCE = "adsb.lol"


def make_source(key: str, opensky_id: str = "", opensky_secret: str = "") -> Source:
    cfg = {c.key: c for c in (ADSB_LOL, AIRPLANES_LIVE, ADSB_FI)}
    if key in cfg:
        return ADSBXSource(cfg[key])
    if key == "opensky":
        return OpenSkySource(opensky_id, opensky_secret)
    raise KeyError(key)


__all__ = ["SOURCES", "DEFAULT_SOURCE", "make_source", "Source", "SourceError"]
