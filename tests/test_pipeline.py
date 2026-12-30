"""Rows here are invented test inputs. They never reach the application's data."""
import json
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from pipeline import atf, config, db, export, geocode, http, parse, run, validate

HEAD = ("LIC_REGN LIC_DIST LIC_CNTY LIC_TYPE LIC_XPRDTE LIC_SEQN LICENSE_NAME BUSINESS_NAME PREMISE_STREET "
        "PREMISE_CITY PREMISE_STATE PREMISE_ZIP_CODE MAIL_STREET MAIL_CITY MAIL_STATE MAIL_ZIP_CODE VOICE_PHONE").split()


def line(seq="1", typ="1", exp="7A", name="TEST LLC", street="1 MAIN ST STE 4", state="NJ", zip_="7030", cnty="17"):
    return ["8", "22", cnty, typ, exp, seq, name, "NULL", street, "HOBOKEN", state, zip_, "PO BOX 1", "HOBOKEN", "NJ", "070301234", "2015550100"]


def load(rows, sep="\t", head=HEAD):
    _, cols, body = parse.read_file("\n".join(sep.join(r) for r in [head, *rows]).encode())
    return parse.normalise_all(cols, body), body


META = dict(source_url="u", filename="f", bytes=1, retrieved_at="2026-01-01T00:00:00Z")


def store(con, rows, edition="2026-01"):
    recs, body = load(rows)
    return db.store_edition(con, {**META, "edition": edition, "sha256": edition}, HEAD, body, recs)


@pytest.mark.parametrize("sep", ["\t", "|", ","])
def test_parse_restores_leading_zeros(sep):
    r = load([line()], sep)[0][0]
    assert r["license_number"] == "8-22-017-01-7A-00001"
    assert (r["zip"], r["mail_zip"], r["business_name"], r["flags"]) == ("07030", "07030-1234", "", [])


def test_xlsx(tmp_path):
    from openpyxl import Workbook
    wb = Workbook(); wb.active.append(HEAD); wb.active.append(line()); wb.save(tmp_path / "a.xlsx")
    _, cols, body = parse.read_file((tmp_path / "a.xlsx").read_bytes())
    assert parse.normalise(cols, body[0])["zip"] == "07030"


def test_unusable_files_are_refused():
    for bad in (b"", b"<!DOCTYPE html><p>Access denied", b"a,b,c\n1,2,3"):
        with pytest.raises(parse.ParseError):
            parse.read_file(bad)
    with pytest.raises(parse.ParseError, match="seqn"):
        load([line()], head=[h if h != "LIC_SEQN" else "X" for h in HEAD])


def test_problem_records_are_flagged_not_dropped():
    recs, _ = load([line(typ="99"), line("2", street="", zip_="", state="ZZ"), line("3"), line("3", name="OTHER")])
    assert len(recs) == 4 and len({r["key"] for r in recs}) == 4
    assert recs[0]["flags"] == ["unrecognised_type"]
    assert set(recs[1]["flags"]) == {"missing_street", "invalid_state", "invalid_zip"}
    assert sum("duplicate_license" in r["flags"] for r in recs) == 1


def test_validation(monkeypatch):
    recs = [{"flags": [], "state": s} for s in list(config.STATES)[:51]] * 2
    monkeypatch.setattr(config, "MIN_ROWS", 50)
    assert validate.check(recs, "2026-02", 100, "2026-01") == []
    for args, why in (((recs, "2025-12", 100, "2026-01"), "older"), ((recs, "2026-02", 200, "2026-01"), "fell"),
                      ((recs[:40], "2026-02"), "Only 40")):
        with pytest.raises(validate.ValidationError, match=why):
            validate.check(*args)


def test_diff_ignores_nothing_and_survives_renewal():
    con = db.connect(":memory:")
    assert store(con, [line("1"), line("2"), line("3")])[1]["new"] is None
    ds, counts = store(con, [line("1"), line("2", exp="0A", cnty="19"), line("4")], "2026-02")
    assert counts == {"new": 1, "removed": 1, "modified": 1}
    row = con.execute("SELECT * FROM changes WHERE dataset_id=? AND kind='modified'", (ds,)).fetchone()
    assert json.loads(row["after"])["xprdte"] == "0A"
    assert con.execute("SELECT COUNT(*) FROM raw_records").fetchone()[0] == 6


def feed(edited, rows, count=None):
    cols = ["USER_" + h for h in HEAD] + atf.POSITION_FIELDS

    def fake(url, **_):
        if "returnCountOnly" in url:
            out = {"count": len(rows) if count is None else count}
        elif "/query" in url:
            after = int(re.search(r"ObjectID%3E(-?\d+)", url).group(1))
            out = {"features": [{"attributes": {"ObjectID": i, **dict(zip(cols, r))}, "geometry": {"x": -74.03, "y": 40.74}}
                                for i, r in enumerate(rows) if i > after][:2]}
        else:
            out = {"objectIdField": "ObjectID", "fields": [{"name": c} for c in cols],
                   "editingInfo": {"dataLastEditDate": edited}}
        return SimpleNamespace(body=json.dumps(out).encode())
    return fake


def test_feed_update_end_to_end(monkeypatch, tmp_path):
    monkeypatch.setattr(config, "RAW_DIR", tmp_path)
    monkeypatch.setattr(atf, "PAUSE", 0)
    monkeypatch.setattr(geocode, "load_centroids", lambda con: None)
    monkeypatch.setattr(validate, "check", lambda *a: [])
    con = db.connect(":memory:")
    good = ["M", 100, "PointAddress", "1 Main St", "NJ", "07030"]
    rows = [[*line(str(i)), *good] for i in range(4)] + [[*line("9"), "M", 100, "Postal", "07030", "NJ", "07030"]]
    monkeypatch.setattr(http, "request", feed(1764700000000, rows))
    assert run.update(con, "manual") == "success"
    assert [r[0] for r in con.execute("SELECT atf_ok FROM licensees ORDER BY seqn")] == [1, 1, 1, 1, 0]
    assert con.execute("SELECT COUNT(*) FROM geocodes").fetchone()[0] == 1
    assert run.update(con, "schedule") == "no_change"
    monkeypatch.setattr(http, "request", feed(1767400000000, rows[:3], count=99))
    assert run.update(con, "schedule") == "failed"          # a partial download never replaces good data
    assert db.current(con)["record_count"] == 5
    assert [r[0] for r in con.execute("SELECT status FROM update_runs")] == ["success", "no_change", "failed"]
    assert "delivered 3" in con.execute("SELECT message FROM update_runs WHERE id=3").fetchone()[0]


def test_failed_store_leaves_current_data():
    con = db.connect(":memory:")
    store(con, [line("1")])
    recs, body = load([line("2"), line("3")])
    recs[1]["key"] = recs[0]["key"]
    with pytest.raises(Exception):
        db.store_edition(con, {**META, "edition": "2026-02", "sha256": "x"}, HEAD, body, recs)
    assert [r["seqn"] for r in con.execute("SELECT seqn FROM licensees")] == ["00001"]
    assert db.current(con)["edition"] == "2026-01"


@pytest.mark.parametrize("raw,clean", [
    ("1 Main St Ste 4", "1 MAIN ST"), ("20 OAK AVE #B", "20 OAK AVE"), ("5 US HWY 1, UNIT 2 REAR", "5 US HWY 1"),
    ("12 FLOOR ST", "12 FLOOR ST"), ("100 FLORIDA AVE", "100 FLORIDA AVE"), ("9 BUILDING RD", "9 BUILDING RD"),
    ("44 BAY ST", "44 BAY ST"), ("7 SPACE PARK DR", "7 SPACE PARK DR")])
def test_clean_street(raw, clean):
    assert geocode.clean_street(raw) == clean


def test_geocoding_caches_and_rejects_bad_matches(monkeypatch, tmp_path):
    con = db.connect(":memory:")
    monkeypatch.setattr(config, "GEOCODE_PAUSE", 0)
    store(con, [line("1"), line("2", street="1 MAIN ST"), line("3", street="2 FAR RD"), line("4", street="PO BOX 9")])
    con.execute("INSERT INTO centroids VALUES ('zip','07030',40.74,-74.03),('year','',2099,0)")
    calls = []

    def fake(url, data=None, **k):
        rows = [l for l in data.decode().splitlines() if l[:1].isdigit() and "," in l]
        calls.append(rows)
        out = []
        for l in rows:
            i = l.split(",")[0]
            if "1 MAIN" in l: out.append(f'"{i}","a","Match","Exact","1 MAIN ST, HOBOKEN, NJ, 07030","-74.03,40.74","1","L"')
            elif "FAR" in l: out.append(f'"{i}","a","Match","Non_Exact","2 FAR RD, CAPE MAY, NJ, 08204","-74.9,38.9","1","L"')
            else: out.append(f'"{i}","a","No_Match"')
        return SimpleNamespace(body="\n".join(out).encode())

    monkeypatch.setattr(http, "request", fake)
    geocode.run(con, log=lambda *_: None)
    assert len(calls[0]) == 3                       # the two suites at 1 MAIN ST are one lookup
    assert export.geocode_stats(con) == (2, 2, 0)
    assert "far" in con.execute("SELECT reason FROM geocodes WHERE street='2 FAR RD'").fetchone()[0]
    assert geocode.run(con, log=lambda *_: None) == 0   # nothing is looked up twice

    st = export.export(con, tmp_path)
    assert st["precision"] == {"atf": 0, "census": 2, "zip": 2, "city": 0, "none": 0}
    assert len((tmp_path / "geocoding-failures.csv").read_text().splitlines()) == 3

    con.execute("INSERT INTO centroids VALUES ('place','NJ|HOBOKEN',34.0,-118.0)")
    assert export.export(con, tmp_path)["precision"]["city"] == 2   # ZIP contradicts the city


@pytest.mark.parametrize("days,due", [(1, False), (13, False), (13.8, True), (15, True)])
def test_refresh_is_due_on_day_14(days, due):
    con = db.connect(":memory:")
    assert run.is_due(con)
    done = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%Y-%m-%dT%H:%M:%SZ")
    con.execute("INSERT INTO update_runs(status,finished_at) VALUES ('success',?)", (done,))
    assert run.is_due(con) is due
