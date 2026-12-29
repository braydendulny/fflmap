"""Write the static JSON files the web app reads."""
import csv
import json
from collections import Counter
from datetime import datetime, timedelta

from . import config
from .db import current, now
from .geocode import km, place_name

EXACT, ZIP, CITY, NONE, CENSUS = 0, 1, 2, 3, 4     # location precision codes, mirrored in web/src/data.js


def _dump(path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":"), ensure_ascii=False))
    tmp.replace(path)


def schedule(con):
    ok = con.execute("SELECT MAX(finished_at) FROM update_runs WHERE status IN ('success','no_change')").fetchone()[0]
    if not ok:
        return None, None
    due = datetime.strptime(ok, "%Y-%m-%dT%H:%M:%SZ") + timedelta(days=config.REFRESH_DAYS)
    return ok, due.strftime("%Y-%m-%dT%H:%M:%SZ")


def geocode_stats(con):
    q = ("SELECT CASE WHEN l.atf_ok THEN 'matched' ELSE COALESCE(g.status,'failed') END s, COUNT(*) n FROM licensees l "
         "LEFT JOIN geocodes g USING(address_key) GROUP BY s")
    d = {r["s"]: r["n"] for r in con.execute(q)}
    return d.get("matched", 0), d.get("failed", 0), d.get("pending", 0)


def export(con, out=None):
    out = out or config.EXPORT_DIR
    (out / "details").mkdir(parents=True, exist_ok=True)
    ds = current(con)
    last_ok, due = schedule(con)
    runs = [dict(r) for r in con.execute("SELECT * FROM update_runs ORDER BY id DESC LIMIT 200")]
    matched, failed, pending = geocode_stats(con)
    status = {
        "generated_at": now(), "source_page": config.ATF_DATASET_PAGE, "listing_page": config.ATF_LISTING_PAGE,
        "license_types": config.LICENSE_TYPES, "states": config.STATES,
        "refresh_days": config.REFRESH_DAYS, "stale_source_days": config.STALE_SOURCE_DAYS, "overdue_grace_days": config.OVERDUE_GRACE_DAYS,
        "last_success": last_ok, "next_due": due, "last_run": runs[0] if runs else None,
        "dataset": {k: ds[k] for k in ds.keys() if k not in ("header", "is_current")} if ds else None,
        "geocoding": {"matched": matched, "failed": failed, "pending": pending},
    }
    _dump(out / "runs.json", runs)
    if not ds:
        _dump(out / "status.json", status)
        return status

    cent = {(r["kind"], r["name"]): (r["lat"], r["lon"]) for r in con.execute("SELECT * FROM centroids")}
    rows = con.execute(
        "SELECT l.*, g.status gs, g.lat, g.lon, g.match_type, g.matched_address, g.reason, g.last_attempt "
        "FROM licensees l LEFT JOIN geocodes g USING(address_key) "
        "ORDER BY l.state, l.city, l.license_name, l.key").fetchall()
    cities, cols = {}, {k: [] for k in ("id", "name", "biz", "type", "city", "state", "zip", "lat", "lon", "prec")}
    details, precision, failures = {}, Counter(), []
    for i, r in enumerate(rows):
        lat = lon = None
        prec = NONE
        if r["atf_ok"]:
            lat, lon, prec = r["atf_lat"], r["atf_lon"], EXACT
        elif r["gs"] == "matched":
            lat, lon, prec = r["lat"], r["lon"], CENSUS
        else:
            z = cent.get(("zip", r["zip"][:5]))
            p = cent.get(("place", f"{r['state']}|{place_name(r['city'])}"))
            # A ZIP far from the stated city is probably a typing error, so the city wins.
            if z and not (p and km(z, p) > config.ZIP_CITY_MAX_KM):
                (lat, lon), prec = z, ZIP
            elif p:
                (lat, lon), prec = p, CITY
        precision[prec] += 1
        for k, v in (("id", r["license_number"]), ("name", r["license_name"]),
                     ("biz", "" if r["business_name"] == r["license_name"] else r["business_name"]),
                     ("type", r["type"]), ("city", cities.setdefault(r["city"], len(cities))),
                     ("state", r["state"]), ("zip", r["zip"]),
                     ("lat", lat and round(lat, 5)), ("lon", lon and round(lon, 5)), ("prec", prec)):
            cols[k].append(v)
        details.setdefault(r["state"] if r["state"] in config.STATES else "other", {})[i] = {
            "street": r["street"], "phone": r["phone"],
            "mail": [r["mail_street"], r["mail_city"], r["mail_state"], r["mail_zip"]],
            "flags": json.loads(r["flags"]), "first_edition": r["first_edition"],
            "match": r["atf_addr_type"] if prec == EXACT else r["match_type"],
            "matched": r["atf_match"] if prec == EXACT else r["matched_address"],
            "reason": None if prec in (EXACT, CENSUS) else r["reason"] or r["atf_reason"], "atf_reason": r["atf_reason"],
            "geocoded_at": r["last_attempt"]}
        if prec not in (EXACT, CENSUS):
            failures.append((r["license_number"], r["license_name"], r["street"], r["city"], r["state"], r["zip"],
                             {ZIP: "Shown at ZIP centre", CITY: "Shown at city centre", NONE: "Not on map"}[prec],
                             r["reason"] or ("Waiting to be geocoded" if r["address_key"] else "No usable street address")))
    status["precision"] = {"atf": precision[EXACT], "census": precision[CENSUS], "zip": precision[ZIP], "city": precision[CITY],
                           "none": precision[NONE]}
    status["version"] = f"{ds['id']}-{matched}-{failed}"
    _dump(out / "records.json", {"version": status["version"], "cities": list(cities), **cols})
    for st, d in details.items():
        _dump(out / "details" / f"{st}.json", d)
    with open(out / "geocoding-failures.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["license_number", "license_name", "street", "city", "state", "zip", "map_position", "reason"])
        w.writerows(failures)
    _dump(out / "status.json", status)      # last, so it never points at data that is not there
    return status
