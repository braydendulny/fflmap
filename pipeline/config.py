"""All tunable settings and official reference tables, in one place."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WORK = Path(os.environ.get("FFL_WORK_DIR", ROOT / "var"))
DB_PATH = Path(os.environ.get("FFL_DB", WORK / "ffl.sqlite"))
RAW_DIR = WORK / "raw"
EXPORT_DIR = Path(os.environ.get("FFL_EXPORT_DIR", ROOT / "web" / "public" / "data"))

ATF_LISTING_PAGE = "https://www.atf.gov/firearms/listing-federal-firearms-licensees"
ATF_DATASET_PAGE = ("https://opendata-atf-geoplatform.hub.arcgis.com/datasets/"
                    "e7a13c9919314e51b240031e697ae095_0/explore")
ATF_SERVICE = ("https://services6.arcgis.com/PrP5ZtrES07DmVmv/arcgis/rest/services/"
               "Federal_Firearm_Licensees_locations/FeatureServer/0")
USER_AGENT = "ffl-map-updater/1.0"

REFRESH_DAYS = 14          # how often ATF is checked
OVERDUE_GRACE_DAYS = 1     # the site warns this many days after a missed refresh
STALE_SOURCE_DAYS = 75     # ATF says monthly; warn if its own data gets older than this

# Validation limits
MIN_ROWS = int(os.environ.get("FFL_MIN_ROWS", "40000"))
MAX_DROP = 0.15            # reject a file that lost more than 15% of records
MAX_GROWTH = 0.50
MAX_UNKNOWN_TYPES = 0.01
MAX_FLAGGED = 0.05
KEEP_RAW_EDITIONS = 3      # raw rows kept in the database (every raw file is archived)

# Geocoding
CENSUS_BATCH_URL = "https://geocoding.geo.census.gov/geocoder/locations/addressbatch"
CENSUS_BENCHMARK = "Public_AR_Current"
GEOCODE_BATCH = 2500       # Census allows 10,000; smaller batches time out less
GEOCODE_PAUSE = 2.0
# ATF address match types precise enough to call a street-address position.
STREET_LEVEL = {"PointAddress", "Subaddress", "StreetAddress", "StreetAddressExt"}
GEOCODE_RETRY_DAYS = 90    # failed addresses are tried again after this long
GEOCODE_MAX_ZIP_KM = 60    # a match further than this from its ZIP is rejected unless the ZIP agrees
ZIP_CITY_MAX_KM = 150       # beyond this a ZIP and its city are treated as contradicting
GAZETTEER_BASE = "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/"

LICENSE_TYPES = {
    "01": "Dealer in Firearms Other Than Destructive Devices",
    "02": "Pawnbroker in Firearms",
    "03": "Collector of Curios and Relics",
    "06": "Manufacturer of Ammunition",
    "07": "Manufacturer of Firearms Other Than Destructive Devices",
    "08": "Importer of Firearms Other Than Destructive Devices",
    "09": "Dealer in Destructive Devices",
    "10": "Manufacturer of Destructive Devices",
    "11": "Importer of Destructive Devices",
}

STATES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California",
    "CO": "Colorado", "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia",
    "FL": "Florida", "GA": "Georgia", "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois",
    "IN": "Indiana", "IA": "Iowa", "KS": "Kansas", "KY": "Kentucky", "LA": "Louisiana",
    "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan", "MN": "Minnesota",
    "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York",
    "NC": "North Carolina", "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon",
    "PA": "Pennsylvania", "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota",
    "TN": "Tennessee", "TX": "Texas", "UT": "Utah", "VT": "Vermont", "VA": "Virginia",
    "WA": "Washington", "WV": "West Virginia", "WI": "Wisconsin", "WY": "Wyoming",
    "PR": "Puerto Rico", "VI": "U.S. Virgin Islands", "GU": "Guam", "AS": "American Samoa",
    "MP": "Northern Mariana Islands",
}
