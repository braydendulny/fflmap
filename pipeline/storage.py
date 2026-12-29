"""Keep the database in a GitHub Release between runs.

  python -m pipeline.storage pull    download the newest database
  python -m pipeline.storage push    upload the database and any new ATF file

Every push adds a new file, and old copies go only after the upload succeeds, so
an interrupted run can never leave the project without a database.
"""
import gzip
import json
import shutil
import subprocess
import sys
from datetime import datetime, timezone

from . import config, db

TAG = "data"
KEEP = 5


def gh(*args):
    return subprocess.run(["gh", *args], check=True, capture_output=True, text=True).stdout


def assets():
    """Asset names in the data release, or None if the release does not exist yet."""
    r = subprocess.run(["gh", "release", "view", TAG, "--json", "assets"], capture_output=True, text=True)
    if r.returncode:
        if "not found" in r.stderr.lower():
            return None
        # Anything else could be a passing outage. Starting empty would lose history.
        raise SystemExit(f"Could not read the data release: {r.stderr}")
    return [a["name"] for a in json.loads(r.stdout)["assets"]]


def databases(names):
    return sorted(n for n in names if n.startswith("ffl-") and n.endswith(".sqlite.gz"))


def pull():
    names = assets()
    if not names or not databases(names):
        print("No stored database yet; starting a new one.")
        return
    name = databases(names)[-1]
    config.WORK.mkdir(parents=True, exist_ok=True)
    gh("release", "download", TAG, "-p", name, "-D", str(config.WORK), "--clobber")
    with gzip.open(config.WORK / name) as src, open(config.DB_PATH, "wb") as dst:
        shutil.copyfileobj(src, dst)
    if db.connect().execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise SystemExit(f"{name} is damaged. Delete it from the data release to use the copy before it.")
    print("Restored", name)


def push():
    names = assets()
    if names is None:
        gh("release", "create", TAG, "--title", "FFL database and original ATF files", "--notes",
           "Written by the update workflow. Do not delete: this is the application's database.")
        names = []
    out = config.WORK / f"ffl-{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}.sqlite.gz"
    with open(config.DB_PATH, "rb") as src, gzip.open(out, "wb") as dst:
        shutil.copyfileobj(src, dst)
    raw = [p for p in config.RAW_DIR.glob("*") if p.name not in names] if config.RAW_DIR.exists() else []
    gh("release", "upload", TAG, str(out), *map(str, raw))
    for name in databases(names)[:-(KEEP - 1)]:
        gh("release", "delete-asset", TAG, name, "--yes")
    print("Saved", out.name, *[p.name for p in raw])


if __name__ == "__main__":
    {"pull": pull, "push": push}[sys.argv[1]]()
