"""Find and download the newest complete FFL listing from ATF.

This is the only file that knows how atf.gov is laid out. If ATF changes its
site, fix it here. A refusal or a layout change raises an error, which the
update records and shows; older data is never passed off as new.
"""
import re
from collections import namedtuple
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import unquote, urljoin, urlparse

from . import config, http

Listing = namedtuple("Listing", "data url filename suffix edition published_at")
# ATF names each edition's page by month, for example /2025-09-complete-listing.
EDITION_PAGE = "https://www.atf.gov/{edition}-complete-listing"
FILE_LINK = re.compile(r'href="([^"]*(?:/media/\d+/download|\.(?:xlsx|csv|txt))[^"]*)"', re.I)


class SourceError(Exception):
    pass


def recent_editions(today=None):
    d = today or datetime.now(timezone.utc)
    m = d.year * 12 + d.month - 1
    return [f"{(m - i) // 12}-{(m - i) % 12 + 1:02d}" for i in range(config.EDITION_LOOKBACK_MONTHS)]


def _suffix(data):
    return ".xlsx" if data[:4] == b"PK\x03\x04" else ".txt"


def _listing(resp, edition):
    name = re.search(r'filename="?([^";]+)', resp.headers.get("Content-Disposition") or "")
    name = name.group(1) if name else unquote(urlparse(resp.url).path.rsplit("/", 1)[-1])
    stamp = resp.headers.get("Last-Modified")
    published = parsedate_to_datetime(stamp).strftime("%Y-%m-%dT%H:%M:%SZ") if stamp else None
    return Listing(resp.body, resp.url, name, _suffix(resp.body), edition, published)


def fetch_latest():
    """Try this month, then earlier months, and return the first edition ATF has published."""
    for edition in recent_editions():
        page_url = EDITION_PAGE.format(edition=edition)
        try:
            page = http.request(page_url)
        except http.FetchError as e:
            if e.status == 404:
                continue
            if e.status == 403:
                raise SourceError("ATF's website refused this server (HTTP 403).") from e
            raise
        if not re.match(rb"\s*<", page.body[:50]):
            return _listing(page, edition)
        body = page.body.decode("utf-8", "replace")
        main = re.search(r"<main.*?</main>", body, re.S)
        links = list(dict.fromkeys(FILE_LINK.findall(main.group(0) if main else body)))
        if len(links) != 1:
            raise SourceError(f"Expected one data file on {page_url} but found {len(links)}. ATF may have changed its site.")
        return _listing(http.request(urljoin(page_url, links[0])), edition)
    raise SourceError(f"ATF has no complete listing for the last {config.EDITION_LOOKBACK_MONTHS} months at the "
                      "expected address. ATF may have changed its site.")


def from_file(source, edition):
    """Load one listing an administrator chose: an atf.gov address or a local file."""
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", edition or ""):
        raise SourceError("Give the edition as YYYY-MM.")
    if "://" in source:
        u = urlparse(source)
        if u.scheme != "https" or not (u.hostname == "atf.gov" or (u.hostname or "").endswith(".atf.gov")):
            raise SourceError("Only https://…atf.gov addresses are accepted.")
        return _listing(http.request(source), edition)
    data = Path(source).read_bytes()
    return Listing(data, config.ATF_LISTING_PAGE, Path(source).name, _suffix(data), edition, None)
