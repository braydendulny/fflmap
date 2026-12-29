"""One small HTTP client with retries, shared by every stage."""
import http.cookiejar
import time
import urllib.error
import urllib.request
from collections import namedtuple

from .config import USER_AGENT

Response = namedtuple("Response", "url status headers body")
_opener = urllib.request.build_opener(
    urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


class FetchError(Exception):
    def __init__(self, msg, status=None):
        super().__init__(msg)
        self.status = status


def request(url, data=None, headers=None, timeout=120, tries=4):
    last = None
    for attempt in range(tries):
        if attempt:
            time.sleep(5 * 3 ** (attempt - 1))
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": USER_AGENT, **(headers or {})})
            with _opener.open(req, timeout=timeout) as r:
                return Response(r.geturl(), r.status, r.headers, r.read())
        except urllib.error.HTTPError as e:
            last = FetchError(f"{url} answered HTTP {e.code}", e.code)
            if e.code in (400, 401, 403, 404, 410):
                break
        except (OSError, http.client.HTTPException) as e:
            last = FetchError(f"{url} could not be reached: {e}")
    raise last
