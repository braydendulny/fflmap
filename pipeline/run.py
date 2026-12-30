"""Command line entry point.

  python -m pipeline.run update --trigger schedule   refresh if 14 days have passed
  python -m pipeline.run update --trigger manual     refresh now
  python -m pipeline.run geocode                     continue pending addresses
  python -m pipeline.run export                      write the web data files
"""
import argparse
import gzip
import hashlib
import json
import sys
import time
from datetime import datetime, timedelta, timezone

from . import atf, config, db, export, geocode, parse, validate


def is_due(con):
    """True on the day the 14 days end, whatever time of day the last success was.

    Without the half-day allowance, a morning run would miss an afternoon due time
    and every refresh would slip to day 15.
    """
    _, due = export.schedule(con)
    soon = datetime.now(timezone.utc) + timedelta(hours=12)
    return due is None or soon.strftime("%Y-%m-%dT%H:%M:%SZ") >= due


def update(con, trigger, source_file=None, edition=None):
    """One update attempt. Always leaves an update_runs row; never harms current data."""
    with con:
        run = con.execute("INSERT INTO update_runs(trigger,started_at,status) VALUES (?,?,'running')",
                          (trigger, db.now())).lastrowid
    status, msg, ds, counts, warnings, cur = "failed", "", None, {}, [], db.current(con)
    try:
        load_centroids_if_possible(con)
        if not source_file and cur and atf.published_at() == cur["published_at"]:
            status, ds = "no_change", cur["id"]
            msg = f"ATF has not changed its list since {cur['edition']}."
            return status
        f = atf.from_file(source_file, edition) if source_file else atf.fetch_latest()
        sha = hashlib.sha256(f.data).hexdigest()
        config.RAW_DIR.mkdir(parents=True, exist_ok=True)
        (config.RAW_DIR / f"atf-ffl-{f.edition}-{sha[:10]}{f.suffix}.gz").write_bytes(gzip.compress(f.data, mtime=0))
        if cur and sha == cur["sha256"]:
            status, msg, ds = "no_change", f"ATF's newest list is still the one from {cur['edition']}.", cur["id"]
        else:
            header, columns, rows = parse.read_file(f.data)
            records = parse.normalise_all(columns, rows)
            warnings = validate.check(records, f.edition, cur and cur["record_count"], cur and cur["edition"])
            meta = dict(edition=f.edition, source_url=f.url, filename=f.filename, sha256=sha,
                        bytes=len(f.data), published_at=f.published_at, retrieved_at=db.now())
            ds, counts = db.store_edition(con, meta, header, rows, records)
            status, msg = "success", f"Loaded ATF's list of {f.edition}."
    except Exception as e:      # every failure must be recorded and shown, whatever its kind
        msg = f"{type(e).__name__}: {e}"
    finally:
        _record(con, run, status, msg, ds, counts, warnings)
    return status


def _record(con, run, status, msg, ds, counts, warnings):
    now_ds = db.current(con)
    with con:
        con.execute("UPDATE update_runs SET finished_at=?,status=?,message=?,dataset_id=?,edition=?,records=?,"
                    "new_count=?,removed_count=?,modified_count=?,warnings=? WHERE id=?",
                    (db.now(), status, msg, ds, now_ds and now_ds["edition"], now_ds and now_ds["record_count"],
                     counts.get("new"), counts.get("removed"), counts.get("modified"), json.dumps(warnings), run))
    print(f"[{status}] {msg}")


def load_centroids_if_possible(con):
    """ZIP centres sharpen the position checks, but a Census outage must not stop an update."""
    try:
        geocode.load_centroids(con)
    except Exception as e:
        print(f"Census ZIP centres are unavailable: {e}", file=sys.stderr)


def run_geocoding(con, minutes):
    """Geocoding trouble is reported but never fails or undoes a data update."""
    note = None
    try:
        geocode.load_centroids(con)
        geocode.run(con, deadline=time.monotonic() + minutes * 60)
    except Exception as e:
        note = f"Geocoding stopped early and will resume tomorrow. {type(e).__name__}: {e}"
        print(note, file=sys.stderr)
    matched, failed, _ = export.geocode_stats(con)
    with con:
        row = con.execute("SELECT id,warnings FROM update_runs ORDER BY id DESC LIMIT 1").fetchone()
        if row:
            w = [x for x in json.loads(row["warnings"] or "[]") if not x.startswith("Geocoding stopped")]
            con.execute("UPDATE update_runs SET geocoded=?,geocode_failures=?,warnings=? WHERE id=?",
                        (matched, failed, json.dumps(w + ([note] if note else [])), row["id"]))


def main(argv=None):
    p = argparse.ArgumentParser(prog="pipeline")
    p.add_argument("command", choices=["update", "geocode", "export"])
    p.add_argument("--trigger", choices=["schedule", "manual"], default="manual")
    p.add_argument("--file", help="load a listing file already downloaded from atf.gov")
    p.add_argument("--edition", help="date of --file, YYYY-MM-DD")
    p.add_argument("--geocode-minutes", type=float, default=240)
    a = p.parse_args(argv)
    con = db.connect()
    status = "skipped"
    if a.command == "update":
        if a.trigger == "schedule" and not is_due(con):
            print("Not due yet:", export.schedule(con)[1])
        else:
            status = update(con, a.trigger, a.file, a.edition)
    if a.command in ("update", "geocode") and db.current(con):
        run_geocoding(con, a.geocode_minutes)
    export.export(con)
    con.execute("VACUUM")
    con.close()
    return 1 if status == "failed" else 0


if __name__ == "__main__":
    sys.exit(main())
