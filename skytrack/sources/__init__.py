# SPDX-License-Identifier: GPL-3.0-only
from skytrack.sources.adsbx_v2 import (ADSB_FI, ADSB_LOL, AIRPLANES_LIVE, ADSBLolTrace,
                                       ADSBXSource)
from skytrack.sources.base import Source, SourceError
from skytrack.sources.opensky import OpenSkySource

# key -> display name; order is the order in the source selector
SOURCES = {
    "adsb.fi": "adsb.fi",
    "adsb.lol": "adsb.lol",
    "airplanes.live": "airplanes.live",
    "opensky": "OpenSky",
}
# adsb.fi: no daily cap. adsb.lol allows only 500 requests/day per IP without a key.
DEFAULT_SOURCE = "adsb.fi"

# One adsb.lol history client per API key, so its quota count survives source switches.
_traces: dict[str, ADSBLolTrace] = {}


def make_source(key: str, opensky_id: str = "", opensky_secret: str = "",
                adsblol_key: str = "") -> Source:
    cfg = {c.key: c for c in (ADSB_LOL, AIRPLANES_LIVE, ADSB_FI)}
    if key in cfg:
        trace = _traces.setdefault(adsblol_key, ADSBLolTrace(adsblol_key))
        return ADSBXSource(cfg[key], adsblol_key, trace)
    if key == "opensky":
        return OpenSkySource(opensky_id, opensky_secret)
    raise KeyError(key)


__all__ = ["SOURCES", "DEFAULT_SOURCE", "make_source", "Source", "SourceError"]
