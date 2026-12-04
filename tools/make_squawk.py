# SPDX-License-Identifier: GPL-3.0-only
"""Build web/data/squawk.js (what a transponder code means, per region) from:

- EUROCONTROL "SSR Code Allocation List for the ICAO EUR Region" (CAL, .xls):
  https://www.eurocontrol.int/publication/secondary-surveillance-radar-code-allocation-list-icao-eur-region-cal
  Convert the .xls to CSV first (no stdlib reader for .xls):
    soffice --headless --convert-to csv --outdir OUT eurocontrol-icao-eur-cal-vX-YY.xls
- NATS "UK SSR Code Allocation List" digital dataset (.xlsx inside a .zip):
  https://nats-uk.ead-it.com/cms-nats/opencms/en/Publications/digital-datasets/
- FAA JO 7110.66H National Beacon Code Allocation Plan, TBL A-1 (typed in below; US public domain)
- DFS AIP VFR Germany ENR 1-19, TMZ listening squawks (typed in below)

Run:  python -I tools/make_squawk.py CAL.csv UK.xlsx "CAL v4.13" "UK 2026-10-29" web/data/squawk.js

Only the columns the tooltip needs are kept, rewritten as short sentences; the source
spreadsheets are never committed (NATS terms forbid redistributing them as published).
"""
import csv
import json
import re
import sys
import zipfile
# stdlib parser is fine here: offline dev tool on files from NATS; expat (Python 3.14) resolves
# no external entities and limits entity expansion.
import xml.etree.ElementTree as ET  # nosec

OCT4 = re.compile(r"[0-7]{4}")

# FAA JO 7110.66H TBL A-1 (05/06/2024). First match wins, so specific entries come first.
# "Block" XX00 means XX00-XX77.
US = [
    ("0000", "0000", "Sent by some UAT ADS-B units after power-up, until the aircraft is under radar coverage."),
    ("1000", "1000", "Used only by ADS-B aircraft; switches off the Mode A code reply."),
    ("1200", "1200", "VFR flight, may or may not be talking to ATC."),
    ("1201", "1201", "VFR flight in the Los Angeles Special Flight Rules Area."),
    ("1202", "1202", "VFR glider."),
    ("1203", "1203", "Lead aircraft of a VFR formation not talking to ATC."),
    ("1205", "1205", "VFR helicopter in the Los Angeles area, or VFR departure from a Washington DC SFRA fringe airport."),
    ("1206", "1206", "VFR public service helicopter in the Los Angeles area."),
    ("1234", "1234", "VFR traffic-pattern work at an airport inside the Washington DC SFRA."),
    ("1255", "1255", "Firefighting aircraft."),
    ("1273", "1275", "Ground test or monitoring transponder."),
    ("1276", "1276", "Entering an Air Defense Identification Zone without contact with ATC."),
    ("1277", "1277", "Designated search-and-rescue aircraft."),
    ("1207", "1272", "VFR code assigned locally for special programmes (e.g. tour operators)."),
    ("4434", "4437", "Weather reconnaissance."),
    ("4453", "4453", "High-altitude scientific balloon."),
    ("4400", "4477", "Reserved for special use; details not published."),
    ("5100", "5277", "Potomac approach, Washington DC Special Flight Rules Area and Flight Restricted Zone."),
    ("5000", "5077", "Reserved for special use; details not published."),
    ("5400", "5477", "Reserved for special use; details not published."),
    ("6100", "6177", "Reserved for special use; details not published."),
    ("6400", "6477", "Reserved for special use; details not published."),
    ("7400", "7400", "Drone (UAV) that has lost its control link."),
    ("7777", "7777", "Reserved for special use; details not published."),
    ("7501", "7577", "Reserved for special use; details not published."),
    ("7601", "7607", "Reserved for special use; details not published."),
    ("7701", "7707", "Reserved for special use; details not published."),
    ("0100", "0477", "Code block for approach control, special and experimental uses."),
    ("2000", "2000", "Oceanic flight without an assigned code."),
]
_EXT = ("05 06 07 10 11 13 14 15 16 17 20 21 22 23 24 25 26 27 30 31 32 33 34 35 36 37 "
        "40 41 56 57 60 62 63 65 66 67 70 71 72 73").split()
_INT = "00 42 43 45 46 47 51 52 53 55".split()
_EXT_TEXT = "Assigned by an en-route centre, from its block for flights that continue into another centre's airspace."
_INT_TEXT = "Assigned by an en-route centre, from its block for flights that stay within that centre's airspace."
US += [(b + "00", b + "77", _EXT_TEXT) for b in _EXT]
US += [("7401", "7477", _EXT_TEXT), ("7610", "7676", _EXT_TEXT), ("7710", "7776", _EXT_TEXT)]
US += [(b + "00", b + "77", _INT_TEXT) for b in _INT]

# DFS AIP VFR ENR 1-19 (19 MAR 2026): TMZ with listening squawk.
_TMZ = [("6102", "Dortmund", "125.225"), ("2677", "Friedrichshafen", "119.925"), ("0424", "Hahn", "125.600"),
        ("4671", "Hamburg", "120.540"), ("4676", "Hannover", "119.490"), ("6102", "Paderborn", "125.225"),
        ("6104", "Münster-Osnabrück", "129.300"), ("6101", "Niederrhein", "119.110"),
        ("4404", "Nürnberg", "129.525"), ("4404", "Leipzig", "126.175"), ("4410", "Dresden", "125.875"),
        ("4472", "Wittmund", "131.015"), ("4410", "Erfurt", "126.175"), ("4471", "Bremen", "124.800"),
        ("4476", "Schleswig", "123.300"), ("4460", "Nordholz", "123.300")]


def de_rows():
    by = {}
    for code, name, freq in _TMZ:
        by.setdefault(code, []).append(f"{name} ({freq} MHz)")
    return [[c, c, "If VFR: listening squawk for the transponder mandatory zone " + " or ".join(v) +
             "; the pilot is monitoring that frequency."] for c, v in sorted(by.items())]


# ICAO location prefixes used in the CAL. 4-letter units without an entry fall back to the country.
NAMES = {
    "DA": "Algeria", "DT": "Tunisia", "EB": "Belgium", "ED": "Germany", "EE": "Estonia", "EF": "Finland",
    "EG": "United Kingdom", "EH": "Netherlands", "EI": "Ireland", "EK": "Denmark", "EN": "Norway",
    "EP": "Poland", "ES": "Sweden", "EV": "Latvia", "EY": "Lithuania", "GC": "Canary Islands",
    "GM": "Morocco", "LA": "Albania", "LB": "Bulgaria", "LC": "Cyprus", "LD": "Croatia", "LE": "Spain",
    "LF": "France", "LG": "Greece", "LH": "Hungary", "LI": "Italy", "LJ": "Slovenia", "LK": "Czechia",
    "LL": "Israel", "LM": "Malta", "LO": "Austria", "LP": "Portugal", "LQ": "Bosnia and Herzegovina",
    "LR": "Romania", "LS": "Switzerland", "LT": "Türkiye", "LU": "Moldova", "LW": "North Macedonia",
    "LY": "Serbia and Montenegro", "LZ": "Slovakia", "UA": "Kazakhstan", "UB": "Azerbaijan",
    "UD": "Armenia", "UG": "Georgia", "UK": "Ukraine", "UT": "Central Asia",
    "UE": "Russia", "UH": "Russia", "UI": "Russia", "UL": "Russia", "UN": "Russia", "UR": "Russia",
    "US": "Russia", "UU": "Russia", "UW": "Russia",
    "EDGG": "Langen centre (Germany)", "EDMM": "Munich centre (Germany)", "EDWW": "Bremen centre (Germany)",
    "EDUU": "Karlsruhe upper centre (Germany)", "EDYY": "Maastricht upper centre (EUROCONTROL)",
    "EGJJ": "Channel Islands", "ELLX": "Luxembourg", "ENOB": "Bodø Oceanic (Norway)",
    "LECB": "Barcelona centre (Spain)", "LECM": "Madrid centre (Spain)", "LECS": "Seville centre (Spain)",
    "LFMM": "Marseille centre (France)", "LIRR": "Rome centre (Italy)", "LIBB": "Brindisi centre (Italy)",
    "LOWW": "Vienna (Austria)", "LPLA": "Azores (Portugal)", "LTAA": "Ankara centre (Türkiye)",
    "LXGB": "Gibraltar", "UMKK": "Kaliningrad (Russia)", "UMMV": "Minsk centre (Belarus)",
}

USE = {("CIV", "ENR"): "civil, en-route", ("CIV", "APP"): "civil, approach", ("MIL", "ENR"): "military",
       ("MIL", "APP"): "military, approach", ("CIV_MIL", "ENR"): "civil and military",
       ("CIV_MIL", "APP"): "civil and military, approach"}


def code(series, part):
    return series.zfill(2) + part.zfill(2)


def eu_rows(path):
    out = []
    with open(path, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            lo, hi = code(r["Series"], r["From"]), code(r["Series"], r["To"])
            if not (OCT4.fullmatch(lo) and OCT4.fullmatch(hi)) or r["A/R"] not in ("A", "R"):
                continue
            remark = " ".join(r["Remarks"].split())
            if re.search(r"protect|yellow|delegat|loan|coordination", remark, re.I):
                remark = ""  # internal coordination notes, meaningless to a spotter
            out.append([lo, hi, r["PA"].strip(), r["Unit"].upper().strip(), r["A/R"],
                        r["Unit which assigned"].upper().strip(),
                        USE.get((r["CIV/MIL"], r["APP"]), ""), remark])
    return out


def xlsx_sheets(path):
    """{sheet name: rows} from an .xlsx, stdlib only (cell values as strings)."""
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    t = "{%s}t" % ns["m"]
    z = zipfile.ZipFile(path)
    strings = []
    if "xl/sharedStrings.xml" in z.namelist():
        for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
            strings.append("".join(x.text or "" for x in si.iter(t)))
    names = [s.get("name") for s in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", ns)]
    out = {}
    for i, name in enumerate(names, 1):
        rows = []
        for row in ET.fromstring(z.read(f"xl/worksheets/sheet{i}.xml")).iter("{%s}row" % ns["m"]):
            vals = {}
            for c in row.findall("m:c", ns):
                col = 0
                for ch in re.match(r"[A-Z]+", c.get("r")).group(0):
                    col = col * 26 + ord(ch) - 64
                v = c.find("m:v", ns)
                if c.get("t") == "inlineStr":
                    vals[col - 1] = "".join(x.text or "" for x in c.iter(t))
                elif v is not None:
                    vals[col - 1] = strings[int(v.text)] if c.get("t") == "s" else v.text
            rows.append([vals.get(j, "") for j in range(max(vals) + 1)] if vals else [])
        out[name] = rows
    return out


def uk_rows(path):
    sheets = xlsx_sheets(path)
    name = next(n for n in sheets if re.fullmatch(r"[A-Z][a-z]{2} \d{4}", n))  # newest month comes first
    rows = sheets[name]
    head = [" ".join(h.split()) for h in rows[0]]
    ix = {k: head.index(k) for k in ("Start", "End", "Controlling Authority", "Function")}
    out = []
    for r in rows[1:]:
        r = r + [""] * (len(head) - len(r))
        lo = r[ix["Start"]].strip().zfill(4)
        hi = (r[ix["End"]].strip() or r[ix["Start"]].strip()).zfill(4)
        if not (OCT4.fullmatch(lo) and OCT4.fullmatch(hi)):
            continue
        func = " ".join(r[ix["Function"]].split())
        auth = " ".join(r[ix["Controlling Authority"]].split())
        if not func:
            continue
        text = func if not auth or auth.lower() in func.lower() else f"{func} ({auth})"
        if len(text) > 220:
            text = text[:217].rsplit(" ", 1)[0] + "…"
        out.append([lo, hi, text])
    return out


def main(cal, uk, cal_ver, uk_ver, dest):
    data = {
        "sources": f"EUROCONTROL {cal_ver}; NATS {uk_ver}; FAA JO 7110.66H; DFS AIP VFR ENR 1-19",
        "names": NAMES, "eu": eu_rows(cal), "uk": uk_rows(uk),
        "us": [list(x) for x in US], "de": de_rows(),
    }
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    with open(dest, "w", encoding="utf-8") as f:
        f.write("// SPDX-License-Identifier: GPL-3.0-only\n"
                "// Generated by tools/make_squawk.py; do not edit. Derived from: " + data["sources"] + ".\n"
                "window.SQUAWK_CODES = " + text + ";\n")
    print(f"{dest}: eu {len(data['eu'])}, uk {len(data['uk'])}, us {len(data['us'])}, de {len(data['de'])}")


if __name__ == "__main__":
    main(*sys.argv[1:6])
