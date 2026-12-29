# US Federal Firearms Licensee map

An interactive map of the licensees in ATF's published
[listing of Federal Firearms Licensees](https://www.atf.gov/firearms/listing-federal-firearms-licensees),
built to refresh every 14 days.

> **Status: not live yet.** ATF's web firewall returned "403 Access Denied" to the workspace
> where this was built, so the download in `pipeline/atf.py` has **not** been confirmed against
> ATF's real files or from GitHub's servers. No ATF data has been loaded. Everything after the
> download has been tested with invented rows, and the Census geocoder with public buildings.

## How it works

| Part | Where | What it does |
|---|---|---|
| Retrieval | `pipeline/atf.py`, `http.py` | Finds and downloads the newest edition from atf.gov |
| Processing | `pipeline/parse.py`, `validate.py` | Reads text or XLSX, normalizes, flags problems, refuses bad editions |
| Database | `pipeline/db.py`, `storage.py` | SQLite: original rows, normalized records, changes, geocodes, update history |
| Geocoding | `pipeline/geocode.py` | US Census batch geocoder, cached by address |
| Export | `pipeline/export.py` | Compact files the browser loads |
| Schedule | `.github/workflows/update.yml` | Runs the update and publishes the site |
| Web app | `web/src/` | `data.js` filters and search, `map.js` map, `panel.js` details, `main.js` page, `admin.js` admin |

No paid service or API key is needed: GitHub Actions and Pages, the Census geocoder, MapLibre
(BSD license) and OpenFreeMap tiles.

**Schedule.** GitHub's scheduler cannot express "every 14 days", so the job wakes daily and contacts
ATF only when 14 days have passed since the last success. A failed update is therefore retried the next day.

**Database.** Kept in the GitHub Release named `data`, with every original ATF file. The five
newest database copies are kept. Do not delete that release.

**If an update fails,** the current data stays live, the failure and its reason appear on the admin
page, the map shows a warning, and GitHub marks the run as failed.

## Turning it on

1. Merge this code to `main`.
2. In **Settings > Pages**, set **Source** to **GitHub Actions**.
3. In **Actions > Update FFL data**, choose **Run workflow**. The first run geocodes every address and
   can take hours; later runs only look up new addresses. Unfinished work continues the next day.
4. The site appears at `https://<owner>.github.io/<repository>/`, with the admin page at `/admin.html`.

## Refreshing by hand

Use **Run workflow**, or the button on the admin page. The button needs a
[fine-grained token](https://github.com/settings/personal-access-tokens/new) limited to this repository with
**Actions: read and write**. It is held only in that browser tab. The admin page itself is public and read-only.

## Reading the map

- A solid marker was matched to its street address. Census places it along the street, not on the rooftop.
- A ring is approximate: the center of its ZIP code or city. The panel says which, and why.
- Records that share a point are listed one by one, never merged.
- "New" and "Removed" compare the two latest editions. A renewal counts as modified, not new.
- License status is not a field in the file layout the parser expects, so the panel says it is not published.

## Maintaining it

- **ATF changed its site:** fix `pipeline/atf.py`. To load one known file meanwhile, give its atf.gov
  address and edition in **Run workflow**.
- **ATF renamed a column:** add the new name to `ALIASES` in `pipeline/parse.py`.
- **A good edition was refused:** the limits are in `pipeline/config.py`.

## Running it locally

    pip install -r requirements.txt pytest && npm ci
    python -m pytest && npm test
    python -m pipeline.run update --file listing.txt --edition 2026-12
    npm run dev
