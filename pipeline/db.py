"""SQLite storage. The schema is the contract between pipeline stages."""
import json
import sqlite3
from datetime import datetime, timezone

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS datasets (
  id INTEGER PRIMARY KEY, edition TEXT, source_url TEXT NOT NULL, filename TEXT,
  sha256 TEXT NOT NULL, bytes INTEGER, published_at TEXT, retrieved_at TEXT NOT NULL,
  header TEXT NOT NULL, record_count INTEGER NOT NULL,
  new_count INTEGER, removed_count INTEGER, modified_count INTEGER, is_current INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS raw_records (
  dataset_id INTEGER NOT NULL REFERENCES datasets(id), line_no INTEGER NOT NULL,
  fields TEXT NOT NULL, PRIMARY KEY (dataset_id, line_no)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS licensees (
  key TEXT PRIMARY KEY, dataset_id INTEGER NOT NULL REFERENCES datasets(id), line_no INTEGER NOT NULL,
  license_number TEXT, regn TEXT, dist TEXT, cnty TEXT, type TEXT, xprdte TEXT, seqn TEXT,
  license_name TEXT, business_name TEXT, street TEXT, city TEXT, state TEXT, zip TEXT,
  mail_street TEXT, mail_city TEXT, mail_state TEXT, mail_zip TEXT, phone TEXT,
  atf_lat REAL, atf_lon REAL, atf_addr_type TEXT, atf_match TEXT,
  atf_ok INTEGER NOT NULL DEFAULT 0, atf_reason TEXT,
  flags TEXT, address_key TEXT, first_edition TEXT);
CREATE INDEX IF NOT EXISTS ix_lic_type_state ON licensees(type, state);
CREATE INDEX IF NOT EXISTS ix_lic_state ON licensees(state, city);
CREATE INDEX IF NOT EXISTS ix_lic_zip ON licensees(zip);
CREATE INDEX IF NOT EXISTS ix_lic_address ON licensees(address_key);
CREATE INDEX IF NOT EXISTS ix_lic_number ON licensees(license_number);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY, dataset_id INTEGER NOT NULL REFERENCES datasets(id),
  key TEXT NOT NULL, kind TEXT NOT NULL CHECK (kind IN ('new','removed','modified')),
  before TEXT, after TEXT);
CREATE INDEX IF NOT EXISTS ix_changes ON changes(dataset_id, kind);
CREATE TABLE IF NOT EXISTS dataset_counts (
  dataset_id INTEGER NOT NULL REFERENCES datasets(id), state TEXT, type TEXT, n INTEGER,
  PRIMARY KEY (dataset_id, state, type)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS geocodes (
  address_key TEXT PRIMARY KEY, street TEXT, city TEXT, state TEXT, zip TEXT,
  status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','matched','failed')),
  lat REAL, lon REAL, match_type TEXT, matched_address TEXT, provider TEXT,
  attempts INTEGER NOT NULL DEFAULT 0, last_attempt TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS ix_geo_status ON geocodes(status);
CREATE TABLE IF NOT EXISTS centroids (
  kind TEXT, name TEXT, lat REAL, lon REAL, PRIMARY KEY (kind, name)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS update_runs (
  id INTEGER PRIMARY KEY, trigger TEXT, started_at TEXT, finished_at TEXT,
  status TEXT, message TEXT, dataset_id INTEGER, edition TEXT, records INTEGER,
  new_count INTEGER, removed_count INTEGER, modified_count INTEGER,
  geocoded INTEGER, geocode_failures INTEGER, warnings TEXT);
"""
FIELDS = ["license_number", "regn", "dist", "cnty", "type", "xprdte", "seqn", "license_name",
          "business_name", "street", "city", "state", "zip", "mail_street", "mail_city",
          "mail_state", "mail_zip", "phone"]
POSITION = ["atf_lat", "atf_lon", "atf_addr_type", "atf_match"]


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def connect(path=None):
    path = path or config.DB_PATH
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.executescript(SCHEMA)
    return con


def current(con):
    return con.execute("SELECT * FROM datasets WHERE is_current=1").fetchone()


def store_edition(con, meta, header, rows, records):
    """Swap in a validated edition. One transaction: all of it lands or none does."""
    from .geocode import address_key, judge_atf_position
    zips = {r["name"]: (r["lat"], r["lon"]) for r in con.execute("SELECT * FROM centroids WHERE kind='zip'")}
    old = {r["key"]: r for r in con.execute("SELECT * FROM licensees")}
    first = not old
    counts = {"new": 0, "removed": 0, "modified": 0}
    with con:
        ds = con.execute(
            "INSERT INTO datasets(edition,source_url,filename,sha256,bytes,published_at,"
            "retrieved_at,header,record_count) VALUES (?,?,?,?,?,?,?,?,?)",
            (meta["edition"], meta["source_url"], meta["filename"], meta["sha256"], meta["bytes"],
             meta.get("published_at"), meta["retrieved_at"], json.dumps(header), len(records))).lastrowid
        con.executemany("INSERT INTO raw_records VALUES (?,?,?)",
                        ((ds, i, json.dumps(r)) for i, r in enumerate(rows)))
        log, live = [], []
        for i, r in enumerate(records):
            was = old.pop(r["key"], None)
            if was is None:
                counts["new"] += 1
                if not first:
                    log.append((ds, r["key"], "new", None, json.dumps({f: r[f] for f in FIELDS})))
            else:
                diff = [f for f in FIELDS if (was[f] or "") != r[f]]
                if diff:
                    counts["modified"] += 1
                    log.append((ds, r["key"], "modified", json.dumps({f: was[f] for f in diff}),
                                json.dumps({f: r[f] for f in diff})))
            why = judge_atf_position(r, zips)
            live.append((r["key"], ds, i, *[r[f] for f in FIELDS], *[r[f] for f in POSITION],
                         int(why is None), why, json.dumps(r["flags"]),
                         address_key(r), was["first_edition"] if was else meta["edition"]))
        for key, was in old.items():
            counts["removed"] += 1
            log.append((ds, key, "removed", json.dumps({f: was[f] for f in FIELDS}), None))
        con.execute("DELETE FROM licensees")
        con.executemany(f"INSERT INTO licensees(key,dataset_id,line_no,{','.join(FIELDS + POSITION)},atf_ok,atf_reason,flags,"
                        f"address_key,first_edition) VALUES ({','.join('?' * (len(FIELDS) + len(POSITION) + 8))})", live)
        con.executemany("INSERT INTO changes(dataset_id,key,kind,before,after) VALUES (?,?,?,?,?)", log)
        con.execute("INSERT INTO dataset_counts SELECT ?,state,type,COUNT(*) FROM licensees "
                    "GROUP BY state,type", (ds,))
        con.execute("INSERT OR IGNORE INTO geocodes(address_key,street,city,state,zip) "
                    "SELECT address_key,street,city,state,substr(zip,1,5) FROM licensees "
                    "WHERE atf_ok=0 AND address_key IS NOT NULL GROUP BY address_key")
        # The first import has nothing to compare with, so it has no change counts.
        if first:
            counts = dict.fromkeys(counts)
        con.execute("UPDATE datasets SET is_current=0")
        con.execute("UPDATE datasets SET is_current=1,new_count=?,removed_count=?,modified_count=? "
                    "WHERE id=?", (counts["new"], counts["removed"], counts["modified"], ds))
        con.execute("DELETE FROM raw_records WHERE dataset_id NOT IN "
                    "(SELECT id FROM datasets ORDER BY id DESC LIMIT ?)", (config.KEEP_RAW_EDITIONS,))
    return ds, counts
