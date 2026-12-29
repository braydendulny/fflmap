"""Positions for licensees.

ATF's feed already carries a position for nearly every record. Each one is checked, and
only addresses without an acceptable one go to the Census Bureau's batch geocoder. Its
answers are cached in the `geocodes` table, so no address is looked up twice.

A Census match is a position on a street segment, not a rooftop. Addresses Census cannot
match are never given a street-level point; the exporter shows them at their ZIP
or city centre, marked approximate.
"""
import csv
import io
import math
import re
import time
import uuid
import zipfile
from datetime import datetime, timedelta, timezone

from . import config, http
from .db import now

UNIT = re.compile(r"[\s,]+(?:(?:SUITE|STE|UNIT|APT|APARTMENT|BLDG|BUILDING|ROOM|RM|FLOOR|FL|LOT|SPACE|SPC|BAY|"
                  r"TRLR|OFFICE|OFC|DEPT)\b\.?\s*[#A-Z0-9-]*|#\s*[A-Z0-9-]+)(?=[\s,]|$).*$")


def clean_street(street):
    s = re.sub(r"\s+", " ", (street or "").upper()).strip()
    cut = UNIT.sub("", s)
    return cut if re.match(r"\S+ \S+", cut) else s


def address_key(r):
    if not r["street"] or not (r["zip"] or r["city"]):
        return None
    return "|".join((clean_street(r["street"]), r["city"].upper(), r["state"], r["zip"][:5]))


def km(a, b):
    la1, lo1, la2, lo2 = map(math.radians, (*a, *b))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 12742 * math.asin(math.sqrt(h))


def judge_atf_position(r, zips):
    """Why ATF's own position cannot be used as a street address, or None if it can."""
    if r["atf_lat"] is None:
        return "ATF gives no position for this address"
    if r["atf_addr_type"] not in config.STREET_LEVEL:
        return "ATF's position is not at street level"
    if r["atf_state"] and r["atf_state"] != r["state"]:
        return f"ATF's position is in another state ({r['atf_state']})"
    centre = zips.get(r["zip"][:5])
    if centre and r["atf_zip"][:5] != r["zip"][:5] and km((r["atf_lat"], r["atf_lon"]), centre) > config.GEOCODE_MAX_ZIP_KM:
        return "ATF's position is too far from the ZIP code"
    return None


def _multipart(name, content):
    b = uuid.uuid4().hex
    body = (f"--{b}\r\nContent-Disposition: form-data; name=\"benchmark\"\r\n\r\n{config.CENSUS_BENCHMARK}\r\n"
            f"--{b}\r\nContent-Disposition: form-data; name=\"addressFile\"; filename=\"{name}\"\r\n"
            f"Content-Type: text/csv\r\n\r\n{content}\r\n--{b}--\r\n").encode()
    return body, f"multipart/form-data; boundary={b}"


def census_batch(rows):
    """rows: (id, street, city, state, zip). Returns {id: (status, kind, address, lat, lon)}."""
    buf = io.StringIO()
    csv.writer(buf).writerows(rows)
    body, ctype = _multipart("addresses.csv", buf.getvalue())
    text = http.request(config.CENSUS_BATCH_URL, data=body, headers={"Content-Type": ctype},
                        timeout=600).body.decode("utf-8", "replace")
    out = {}
    for r in csv.reader(io.StringIO(text)):
        if len(r) < 3 or not r[0].isdigit():
            continue
        if r[2] == "Match" and len(r) >= 6 and "," in r[5]:
            lon, lat = map(float, r[5].split(","))
            out[int(r[0])] = ("Match", r[3], r[4], lat, lon)
        else:
            out[int(r[0])] = (r[2], None, None, None, None)
    if len(out) < len(rows) * 0.9:
        raise http.FetchError(f"Census returned {len(out)} of {len(rows)} results.")
    return out


def _reject_reason(row, res, zips):
    """Why a Census match is not believable, or None."""
    _, _, matched, lat, lon = res
    parts = [p.strip() for p in matched.split(",")]
    if len(parts) >= 3 and parts[-2] != row["state"]:
        return f"Match was in another state ({parts[-2]})"
    centre = zips.get(row["zip"])
    if centre and parts[-1][:5] != row["zip"] and km((lat, lon), centre) > config.GEOCODE_MAX_ZIP_KM:
        return "Match was too far from the ZIP code"
    return None


def run(con, limit=None, deadline=None, log=print):
    """Geocode pending addresses. Progress is saved after every batch."""
    retry = (datetime.now(timezone.utc) - timedelta(days=config.GEOCODE_RETRY_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    todo = con.execute(
        "SELECT rowid AS id,* FROM geocodes g WHERE (status='pending' OR (status='failed' AND last_attempt<?)) "
        "AND EXISTS (SELECT 1 FROM licensees l WHERE l.address_key=g.address_key AND l.atf_ok=0) "
        "ORDER BY status DESC, state LIMIT ?", (retry, limit or -1)).fetchall()
    zips = {r["name"]: (r["lat"], r["lon"]) for r in con.execute("SELECT * FROM centroids WHERE kind='zip'")}
    done = 0
    for i in range(0, len(todo), config.GEOCODE_BATCH):
        if deadline and time.monotonic() > deadline:
            log("Time budget used; the remaining addresses continue on the next run.")
            break
        chunk = todo[i:i + config.GEOCODE_BATCH]
        by_id = {r["id"]: r for r in chunk}
        res = census_batch([(r["id"], clean_street(r["street"]), r["city"], r["state"], r["zip"]) for r in chunk])
        reasons = {}
        good = {}
        for k, r in by_id.items():
            v = res.get(k)
            if v and v[0] == "Match":
                why = _reject_reason(r, v, zips)
                if why is None:
                    good[k] = v
                else:
                    reasons[k] = why
            else:
                reasons[k] = "More than one possible match" if v and v[0] == "Tie" else "No match for this address"
        # Second pass: postal city names often differ from Census names, so try street + ZIP.
        again = [k for k in reasons if by_id[k]["zip"] and re.match(r"\d", by_id[k]["street"])]
        if again:
            time.sleep(config.GEOCODE_PAUSE)
            res2 = census_batch([(k, clean_street(by_id[k]["street"]), "", "", by_id[k]["zip"]) for k in again])
            for k in again:
                v = res2.get(k)
                if v and v[0] == "Match" and _reject_reason(by_id[k], v, zips) is None:
                    good[k] = v
                    reasons.pop(k)
        t = now()
        with con:
            con.executemany(
                "UPDATE geocodes SET status='matched',match_type=?,matched_address=?,lat=?,lon=?,"
                "provider='US Census Geocoder',attempts=attempts+1,last_attempt=?,reason=NULL WHERE rowid=?",
                [(v[1], v[2], v[3], v[4], t, k) for k, v in good.items()])
            con.executemany("UPDATE geocodes SET status='failed',attempts=attempts+1,last_attempt=?,reason=? "
                            "WHERE rowid=?", [(t, why, k) for k, why in reasons.items()])
        done += len(chunk)
        log(f"Geocoded {done:,}/{len(todo):,} addresses; {len(good):,} of the last {len(chunk):,} matched")
        time.sleep(config.GEOCODE_PAUSE)
    return done


def load_centroids(con, log=print):
    """Load official ZIP and place centres from the newest Census Gazetteer, once a year."""
    year = datetime.now(timezone.utc).year
    have = con.execute("SELECT MAX(lat) FROM centroids WHERE kind='year'").fetchone()[0]
    if have and have >= year - 1:
        return
    for y in range(year, year - 4, -1):
        base = f"{config.GAZETTEER_BASE}{y}_Gazetteer/{y}_Gaz_"
        try:
            files = {k: http.request(base + n).body for k, n in
                     (("zip", "zcta_national.zip"), ("place", "place_national.zip"))}
            break
        except http.FetchError as e:
            err = e
    else:
        raise err
    rows = [("year", "", y, 0)]
    for kind, data in files.items():
        z = zipfile.ZipFile(io.BytesIO(data))
        text = z.read(z.namelist()[0]).decode("utf-8-sig")
        head, *lines = text.splitlines()
        delim = "|" if "|" in head else "\t"
        for r in csv.DictReader([delim.join(h.strip() for h in head.split(delim)), *lines], delimiter=delim):
            name = r["GEOID"].strip()
            if kind == "place":
                name = r["USPS"].strip() + "|" + place_name(r["NAME"])
            rows.append((kind, name, float(r["INTPTLAT"]), float(r["INTPTLONG"])))
    with con:
        con.execute("DELETE FROM centroids")
        con.executemany("INSERT OR IGNORE INTO centroids VALUES (?,?,?,?)", rows)
    log(f"Loaded {len(rows):,} ZIP and place centres from the {y} Census Gazetteer")


def place_name(name):
    name = re.sub(r"\s+(city|town|village|borough|CDP|municipality|comunidad|zona urbana|"
                  r"city and borough|\(balance\))$", "", name.strip())
    return re.sub(r"[^A-Z ]", "", name.upper().replace("SAINT ", "ST ")).strip()
