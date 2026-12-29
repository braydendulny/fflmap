"""Find and download the newest FFL listing that ATF publishes.

Source: ATF's own feature service on ArcGIS Online, listed on data.gov. ATF fills it
from the listing on atf.gov. The atf.gov pages themselves answer automated requests
with HTTP 403, so they are not used.

This is the only file that knows where ATF keeps its data. If ATF moves it, fix it
here. Any refusal or surprise raises an error, which the update records and shows;
older data is never passed off as new.
"""
import json
import re
import time
from collections import namedtuple
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

from . import config, http

Listing = namedtuple("Listing", "data url filename suffix edition published_at")
PAGE = 2000             # the service's own maximum
PAUSE = 0.5
# ATF's list columns carry this prefix; the rest are ATF's own geocoding results.
LIST_PREFIX = "USER_"
POSITION_FIELDS = ["Status", "Score", "Addr_type", "Match_addr", "RegionAbbr", "Postal"]


class SourceError(Exception):
    pass


def _get(path, **params):
    """Ask ATF's service. ArcGIS reports errors inside a 200 answer, so look for them."""
    url = f"{config.ATF_SERVICE}{path}?{urlencode({'f': 'json', **params})}"
    try:
        out = json.loads(http.request(url).body)
    except http.FetchError as e:
        if e.status == 403:
            raise SourceError("ATF's data service refused this server (HTTP 403).") from e
        raise
    except ValueError as e:
        raise SourceError("ATF's data service did not answer with JSON.") from e
    if "error" in out:
        raise SourceError(f"ATF's data service answered: {out['error'].get('message') or out['error']}")
    return out


def _edited(meta):
    ms = (meta.get("editingInfo") or {}).get("dataLastEditDate")
    if not ms:
        raise SourceError("ATF's data service no longer says when its data last changed.")
    return datetime.fromtimestamp(ms / 1000, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def published_at():
    """When ATF last changed the data. Lets an update skip a list it already has."""
    return _edited(_get(""))


def fetch_latest():
    meta = _get("")
    published = _edited(meta)
    oid = meta.get("objectIdField") or "ObjectID"
    names = [f["name"] for f in meta["fields"]]
    fields = [n for n in names if n.startswith(LIST_PREFIX)] + [n for n in POSITION_FIELDS if n in names]
    if not any(n.startswith(LIST_PREFIX) for n in fields):
        raise SourceError("ATF's data service no longer has the licensee columns.")
    total = _get("/query", where="1=1", returnCountOnly="true")["count"]
    rows, last = [], -1
    while True:
        page = _get("/query", where=f"{oid}>{last}", outFields=",".join([oid, *fields]), orderByFields=oid,
                    resultRecordCount=PAGE, outSR=4326).get("features", [])
        if not page:
            break
        for f in page:
            g = f.get("geometry") or {}
            rows.append([*(f["attributes"].get(n) for n in fields), g.get("y"), g.get("x")])
        last = page[-1]["attributes"][oid]
        time.sleep(PAUSE)
    if len(rows) != total:
        raise SourceError(f"ATF's data service listed {total:,} records but delivered {len(rows):,}.")
    if published_at() != published:
        raise SourceError("ATF changed the data during the download. The next run will fetch the new list.")
    head = [n.removeprefix(LIST_PREFIX) if n.startswith(LIST_PREFIX) else "ATF_" + n for n in fields]
    data = json.dumps({"source": config.ATF_SERVICE, "published_at": published,
                       "columns": [*head, "ATF_LAT", "ATF_LON"], "rows": rows}, separators=(",", ":")).encode()
    return Listing(data, config.ATF_DATASET_PAGE, f"atf-ffl-{published[:10]}.json", ".json", published[:10], published)


def from_file(path, edition):
    """Load a listing file an administrator downloaded from atf.gov by hand."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])-\d\d", edition or ""):
        raise SourceError("Give the list's date as YYYY-MM-DD.")
    data = Path(path).read_bytes()
    suffix = ".xlsx" if data[:4] == b"PK\x03\x04" else ".json" if data[:1] == b"{" else ".txt"
    return Listing(data, config.ATF_LISTING_PAGE, Path(path).name, suffix, edition, None)
