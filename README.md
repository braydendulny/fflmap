# US Federal Firearms Licensee map

An interactive map of the licensees in ATF's published
[listing of Federal Firearms Licensees](https://www.atf.gov/firearms/listing-federal-firearms-licensees),
built to refresh every 14 days.

## Where the data comes from

ATF's website (atf.gov) refuses automated requests with "403 Access Denied", from both the workspace
where this was built and GitHub's servers. The updater therefore reads
[ATF's own open-data feed](https://opendata-atf-geoplatform.hub.arcgis.com/datasets/e7a13c9919314e51b240031e697ae095_0/explore),
which ATF fills from the same listing and [lists on data.gov](https://catalog.data.gov/dataset/federal-firearms-licensees).
It carries the listing's columns plus a map position for nearly every record.

- ATF describes the feed as updated monthly. This app checks every 14 days, so some checks find no new list.
- The feed gives the date ATF last changed it, not the month the list covers. That date is shown on the map.
- Type 03 (collector) licenses are not in ATF's list, so that filter shows zero.
- License status is not in ATF's list, so the panel says it is not published.

## How it works

| Part | Where | What it does |
|---|---|---|
| Retrieval | `pipeline/atf.py`, `http.py` | Downloads ATF's open-data feed and checks the download is complete |
| Processing | `pipeline/parse.py`, `validate.py` | Reads text or XLSX, normalizes, flags problems, refuses bad editions |
| Database | `pipeline/db.py`, `storage.py` | SQLite: original rows, normalized records, changes, geocodes, update history |
| Geocoding | `pipeline/geocode.py` | Checks ATF's positions; sends the rest to the US Census geocoder, cached by address |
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
3. In **Actions > Update FFL data**, choose **Run workflow**. A run
   takes a few minutes.
4. The site appears at `https://<owner>.github.io/<repository>/`, with the admin page at `/admin.html`.

## Refreshing by hand

Use **Run workflow**, or the button on the admin page. The button needs a
[fine-grained token](https://github.com/settings/personal-access-tokens/new) limited to this repository with
**Actions: read and write**. It is held only in that browser tab. The admin page itself is public and read-only.

## Reading the map

- A solid marker is at its street address: ATF's own position, or a Census match placed along the street.
- A ring is approximate: the center of its ZIP code or city. The panel says which, and why.
- Records that share a point are listed one by one, never merged.
- "New" and "Removed" compare the two latest editions. A renewal counts as modified, not new.

## Maintaining it

- **Water names:** `WATER_NAMES` in `web/src/config.js` sets which background labels are renamed.
- **Territories changed:** edit the state lists in `TERRITORIES` in `web/src/config.js`.
- **ATF moved its feed:** change `ATF_SERVICE` in `pipeline/config.py`, or the logic in `pipeline/atf.py`.
- **ATF renamed a column:** add the new name to `ALIASES` in `pipeline/parse.py`.
- **A good edition was refused:** the limits are in `pipeline/config.py`.

## Running it locally

    pip install -r requirements.txt pytest && npm ci
    python -m pytest && npm test
    python -m pipeline.run update 
    npm run dev

To load a list downloaded by hand from atf.gov, add `--file listing.txt --edition 2026-12-02` to the update.
