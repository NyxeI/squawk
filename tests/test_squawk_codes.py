# SPDX-License-Identifier: GPL-3.0-only
"""tools/make_squawk.py: squawk code tables. Input rows are invented, not recorded source data."""
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import make_squawk as ms  # noqa: E402


def first_us(code):
    return next(t for lo, hi, t in ms.US if lo <= code <= hi)


def test_us_specific_entries_win():
    assert first_us("4434") == "Weather reconnaissance."
    assert "Potomac" in first_us("5101")
    assert first_us("1255") == "Firefighting aircraft."
    assert "another centre" in first_us("6627") and "stay within" in first_us("4201")


def test_eu_rows(tmp_path):
    p = tmp_path / "cal.csv"
    p.write_text("Series,From,To,PA,Unit,CIV/MIL,APP,Unit which assigned,A/R,Destination,Via,Protection,Remarks,Ver\n"
                 "1,0,17,EUR-B,ed,CIV,APP,,A,ED,,,Invented remark,V1\n"
                 "12,1,77,EUR-B,EDYY,CIV,ENR,EB,R,ALL,,,Protection by X,V1\n"
                 "9,0,77,EUR-B,ED,CIV,ENR,,A,ED,,,,V1\n"            # 9 is not octal: dropped
                 "13,0,7,EUR-B,ED,CIV,ENR,,X,ED,,,,V1\n")            # A/R must be A or R
    assert ms.eu_rows(p) == [["0100", "0117", "EUR-B", "ED", "A", "", "civil, approach", "Invented remark"],
                             ["1201", "1277", "EUR-B", "EDYY", "R", "EB", "civil, en-route", ""]]


def test_uk_rows(tmp_path):
    def cell(ref, text):
        return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'
    rows = [["Conspicuity", "Start", "End", "Code Range", "Controlling\nAuthority", "Function"],
            ["*", "1", "", "*0001", "Invented Unit", "Invented purpose"],
            ["", "4501", "4516", "4501-4516", "", "Invented Approach"],
            ["", "", "", "", "", ""], ["", "9999", "", "", "X", "not octal"]]
    xml = "".join(f'<row r="{i}">' + "".join(cell(f"{'ABCDEF'[j]}{i}", v) for j, v in enumerate(r) if v) + "</row>"
                  for i, r in enumerate(rows, 1))
    p = tmp_path / "uk.xlsx"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                   '<sheets><sheet name="Nov 2026"/><sheet name="Notes"/></sheets></workbook>')
        z.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/'
                   f'spreadsheetml/2006/main"><sheetData>{xml}</sheetData></worksheet>')
        z.writestr("xl/worksheets/sheet2.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/'
                   'spreadsheetml/2006/main"><sheetData/></worksheet>')
    assert ms.uk_rows(p) == [["0001", "0001", "Invented purpose (Invented Unit)"],
                             ["4501", "4516", "Invented Approach"]]


def test_de_rows_merge_shared_codes():
    rows = {r[0]: r[2] for r in ms.de_rows()}
    assert "Nürnberg" in rows["4404"] and "Leipzig" in rows["4404"]


def test_bundled_table_is_well_formed():
    text = (ROOT / "web/data/squawk.js").read_text(encoding="utf-8")
    data = json.loads(text.split("window.SQUAWK_CODES = ", 1)[1].rstrip().rstrip(";"))
    assert {"sources", "names", "eu", "uk", "us", "de"} <= data.keys()
    for key in ("eu", "uk", "us", "de"):
        assert data[key], key
        for r in data[key]:
            assert len(r[0]) == len(r[1]) == 4 and r[0] <= r[1], (key, r)
