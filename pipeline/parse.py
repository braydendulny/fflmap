"""Read an ATF listing file (delimited text or XLSX) and normalise its records.

Nothing is dropped here: a problem with a record becomes a flag on that record.
"""
import csv
import io
import json
import re
import zipfile
from collections import Counter

from .config import LICENSE_TYPES, STATES

# canonical field -> header spellings, compared with punctuation and case removed
ALIASES = {
    "regn": ["licregn", "licenseregn", "region"],
    "dist": ["licdist", "licensedist", "district"],
    "cnty": ["liccnty", "licensecnty", "licensecounty"],
    "type": ["lictype", "licensetype", "ffltype"],
    "xprdte": ["licxprdte", "licensexprdte", "licensexpirationdate", "expirdate"],
    "seqn": ["licseqn", "licenseseqn", "licensesequence"],
    "license_name": ["licensename", "licname", "licenseename"],
    "business_name": ["businessname", "tradename"],
    "street": ["premisestreet", "premisesstreet", "premiseaddress"],
    "city": ["premisecity", "premisescity"],
    "state": ["premisestate", "premisesstate"],
    "zip": ["premisezipcode", "premiseszipcode", "premisezip"],
    "mail_street": ["mailstreet", "mailingstreet"],
    "mail_city": ["mailcity", "mailingcity"],
    "mail_state": ["mailstate", "mailingstate"],
    "mail_zip": ["mailzipcode", "mailingzipcode", "mailzip"],
    "phone": ["voicephone", "voicetelephone", "phone"],
    # Position columns, present only in ATF's open-data feed.
    "atf_status": ["atfstatus"], "atf_score": ["atfscore"], "atf_addr_type": ["atfaddrtype"],
    "atf_match": ["atfmatchaddr"], "atf_state": ["atfregionabbr"], "atf_zip": ["atfpostal"],
    "atf_lat": ["atflat"], "atf_lon": ["atflon"],
}
REQUIRED = ["regn", "dist", "cnty", "type", "xprdte", "seqn", "license_name",
            "street", "city", "state", "zip"]


class ParseError(Exception):
    pass


def _key(h):
    return re.sub(r"[^a-z0-9]", "", str(h or "").lower())


def map_header(cells):
    """Return {canonical field: column index} for the columns we recognise."""
    keys = [_key(c) for c in cells]
    return {f: next(keys.index(n) for n in names if n in keys)
            for f, names in ALIASES.items() if any(n in keys for n in names)}


def _rows(data: bytes):
    if data[:1] == b"{":
        d = json.loads(data)
        yield d["columns"]
        for row in d["rows"]:
            yield ["" if c is None else str(c) for c in row]
        return
    if data[:4] == b"PK\x03\x04":
        names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        if "xl/workbook.xml" not in names:
            raise ParseError("The download is a ZIP archive, not a listing file.")
        from openpyxl import load_workbook
        ws = load_workbook(io.BytesIO(data), read_only=True, data_only=True).worksheets[0]
        for row in ws.iter_rows(values_only=True):
            yield ["" if c is None else str(c) for c in row]
        return
    if re.match(rb"\s*<(!doctype|html)", data[:200], re.I):
        raise ParseError("ATF returned a web page instead of a data file.")
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = data.decode("cp1252", errors="replace")
    first = text.split("\n", 1)[0]
    delim = max("\t|,;", key=first.count)
    quoting = csv.QUOTE_NONE if delim in "\t|" else csv.QUOTE_MINIMAL
    yield from csv.reader(io.StringIO(text, newline=""), delimiter=delim, quoting=quoting)


def read_file(data: bytes):
    """Return (header, field map, raw rows). Raises ParseError if unusable."""
    if not data:
        raise ParseError("The downloaded file is empty.")
    rows = _rows(data)
    header = columns = None
    for i, row in enumerate(rows):
        columns = map_header(row)
        if len(columns) >= 6:
            header = [c.strip() for c in row]
            break
        if i > 20:
            break
    if header is None:
        raise ParseError("No recognisable ATF column headings were found.")
    missing = [f for f in REQUIRED if f not in columns]
    if missing:
        raise ParseError("Required ATF columns are missing: " + ", ".join(missing))
    body = [r for r in rows if any(c.strip() for c in r)]
    return header, columns, body


def _clean(s):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return "" if s.upper() in ("NULL", "N/A") else s


def _digits(s, width):
    s = re.sub(r"\.0$", "", _clean(s))
    return s.zfill(width) if s.isdigit() else s.upper()


def _zip(s):
    d = re.sub(r"\D", "", re.sub(r"\.0$", "", _clean(s)))
    if not d:
        return ""
    d = d.zfill(5) if len(d) <= 5 else d.zfill(9)
    return d if len(d) == 5 else f"{d[:5]}-{d[5:]}" if len(d) == 9 else d


def normalise(columns, row):
    get = lambda f: row[columns[f]] if f in columns and columns[f] < len(row) else ""
    r = {f: _clean(get(f)) for f in ALIASES}
    r["regn"] = _digits(get("regn"), 1)
    r["dist"] = _digits(get("dist"), 2)
    r["cnty"] = _digits(get("cnty"), 3)
    r["type"] = _digits(get("type"), 2)
    r["seqn"] = _digits(get("seqn"), 5)
    r["xprdte"] = r["xprdte"].upper()
    r["state"], r["mail_state"] = r["state"].upper(), r["mail_state"].upper()
    r["zip"], r["mail_zip"] = _zip(get("zip")), _zip(get("mail_zip"))
    r["license_number"] = "-".join(r[k] for k in ("regn", "dist", "cnty", "type", "xprdte", "seqn"))

    r["atf_lat"], r["atf_lon"] = (float(r[k]) if r[k] else None for k in ("atf_lat", "atf_lon"))
    flags = []
    if r["type"] not in LICENSE_TYPES:
        flags.append("unrecognised_type")
    if not (r["regn"] and r["dist"] and r["seqn"]):
        flags.append("incomplete_license_number")
    if not (r["license_name"] or r["business_name"]):
        flags.append("missing_name")
    if not r["street"]:
        flags.append("missing_street")
    if not r["city"]:
        flags.append("missing_city")
    if r["state"] not in STATES:
        flags.append("invalid_state")
    if not re.fullmatch(r"\d{5}(-\d{4})?", r["zip"]):
        flags.append("invalid_zip")
    r["flags"] = flags
    return r


def normalise_all(columns, rows):
    """Normalise every row and give each a stable key.

    The key leaves out the county and expiry parts of the license number, which
    change when a licensee moves or renews. Rows that share a key are all kept.
    """
    out = [normalise(columns, r) for r in rows]
    seen = Counter()
    for r in sorted(out, key=lambda r: (r["license_number"], r["license_name"], r["street"])):
        base = "-".join((r["regn"], r["dist"], r["type"], r["seqn"]))
        seen[base] += 1
        r["key"] = base if seen[base] == 1 else f"{base}#{seen[base]}"
        if seen[base] > 1:
            r["flags"].append("duplicate_license")
    return out
