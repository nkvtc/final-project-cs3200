"""Download every raw data file the project needs into data/raw/.

Run from the repo root:
    python scripts/download_data.py            # everything
    python scripts/download_data.py fema noaa  # only some groups

Files that already exist are skipped, so re-running is safe and resumes
an interrupted download. No API keys are needed.
"""
import re
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
YEARS = range(1998, 2025)  # 1998-2024: first year of FEMA aid-project data through last complete year
HEADERS = {"User-Agent": "cs3200-final-project data download (student project)"}


def fetch(url, dest, retries=3):
    """Stream url to dest, skipping files that already exist."""
    dest = Path(dest)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  skip  {dest.relative_to(ROOT)} (already downloaded)")
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    for attempt in range(1, retries + 1):
        try:
            t0 = time.time()
            with requests.get(url, headers=HEADERS, stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(tmp, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
            tmp.replace(dest)
            mb = dest.stat().st_size / 1e6
            print(f"  ok    {dest.relative_to(ROOT)}  {mb:,.1f} MB  {time.time() - t0:.0f}s")
            return
        except Exception as e:  # network hiccup: retry with backoff
            print(f"  retry {attempt}/{retries} {url}: {e}")
            time.sleep(5 * attempt)
    raise RuntimeError(f"failed to download {url}")


def fema():
    """OpenFEMA full-dataset CSV exports (always the latest version)."""
    print("FEMA")
    base = "https://www.fema.gov/api/open"
    for name, ver in [
        ("DisasterDeclarationsSummaries", "v2"),          # every declaration, one row per county
        ("PublicAssistanceFundedProjectsDetails", "v2"),  # aid to local governments, per project
        ("HousingAssistanceOwners", "v2"),                # aid to homeowners, by disaster + ZIP
        ("HousingAssistanceRenters", "v2"),               # aid to renters, by disaster + ZIP
    ]:
        fetch(f"{base}/{ver}/{name}.csv", RAW / "fema" / f"{name}.csv")


def noaa():
    """NOAA Storm Events 'details' files, one gzip CSV per year (newest revision of each)."""
    print("NOAA Storm Events")
    base = "https://www.ncei.noaa.gov/pub/data/swdi/stormevents/csvfiles/"
    listing = requests.get(base, headers=HEADERS, timeout=60).text
    files = re.findall(r'href="(StormEvents_details-ftp_v1\.0_d(\d{4})_c(\d{8})\.csv\.gz)"', listing)
    newest = {}
    for fname, year, created in files:
        if int(year) in YEARS and created > newest.get(year, ("", ""))[1]:
            newest[year] = (fname, created)
    missing = [y for y in YEARS if str(y) not in newest]
    if missing:
        print(f"  warning: no file found for years {missing}")
    for year in sorted(newest):
        fname = newest[year][0]
        fetch(base + fname, RAW / "noaa" / fname)


def census():
    """County income/poverty (SAIPE) by year, and county population estimates."""
    print("Census")
    saipe = "https://www2.census.gov/programs-surveys/saipe/datasets"
    for y in YEARS:
        yy = f"{y % 100:02d}"
        # older years are .dat, newer years .txt; both use the same fixed-width layout
        for ext in ("txt", "dat"):
            url = f"{saipe}/{y}/{y}-state-and-county/est{yy}all.{ext}"
            if requests.head(url, headers=HEADERS, timeout=60).status_code == 200:
                fetch(url, RAW / "census" / "saipe" / f"est{yy}all.{ext}")
                break
        else:
            print(f"  warning: no SAIPE file for {y}")
    pop = "https://www2.census.gov/programs-surveys/popest/datasets"
    for path in [
        "2000-2010/intercensal/county/co-est00int-tot.csv",
        "2010-2020/counties/totals/co-est2020-alldata.csv",
        "2020-2024/counties/totals/co-est2024-alldata.csv",
    ]:
        fetch(f"{pop}/{path}", RAW / "census" / "population" / Path(path).name)


def cpi_bls():
    """Monthly CPI-U (all items, US city average, not seasonally adjusted) from the BLS API.

    The keyless v1 API returns at most 10 years per request, so we ask in chunks.
    """
    dest = RAW / "reference" / "cpi_u_monthly.csv"
    if dest.exists():
        print(f"  skip  {dest.relative_to(ROOT)} (already downloaded)")
        return
    rows = []
    for start in range(YEARS.start, YEARS.stop, 10):
        end = min(start + 9, YEARS.stop - 1)
        r = requests.post("https://api.bls.gov/publicAPI/v1/timeseries/data/",
                          json={"seriesid": ["CUUR0000SA0"], "startyear": str(start), "endyear": str(end)},
                          headers=HEADERS, timeout=60)
        r.raise_for_status()
        body = r.json()
        if body.get("status") != "REQUEST_SUCCEEDED":
            raise RuntimeError(f"BLS API error: {body.get('message')}")
        for d in body["Results"]["series"][0]["data"]:
            if d["period"].startswith("M") and d["period"] != "M13":  # M13 = annual average
                rows.append((int(d["year"]), int(d["period"][1:]), d["value"]))
    rows.sort()
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "w") as f:
        f.write("year,month,cpi_u\n")
        f.writelines(f"{y},{m},{v}\n" for y, m, v in rows)
    print(f"  ok    {dest.relative_to(ROOT)}  {len(rows)} months")


def reference():
    """Small lookup files: county list, rural codes, NOAA zone-to-county map, inflation."""
    print("Reference")
    fetch("https://www2.census.gov/geo/docs/reference/codes2020/national_county2020.txt",
          RAW / "reference" / "national_county2020.txt")
    fetch("https://ers.usda.gov/sites/default/files/_laserfiche/DataFiles/53251/Ruralurbancontinuumcodes2023.csv",
          RAW / "reference" / "Ruralurbancontinuumcodes2023.csv")
    cpi_bls()
    # county outlines for the maps in the app (GeoJSON keyed by 5-digit FIPS)
    fetch("https://raw.githubusercontent.com/plotly/datasets/master/geojson-counties-fips.json",
          RAW / "reference" / "geojson-counties-fips.json")
    # NWS zone-county correlation file: the page links the current version
    page = requests.get("https://www.weather.gov/gis/ZoneCounty", headers=HEADERS, timeout=60).text
    links = re.findall(r'href="(/source/gis/Shapefiles/County/(bp\d\d[a-z]{2}\d\d)\.dbx)"', page)
    if not links:
        raise RuntimeError("could not find the zone-county file link on weather.gov")
    href, name = links[-1]  # last link on the page is the newest
    fetch("https://www.weather.gov" + href, RAW / "reference" / f"zone_county_{name}.dbx")


GROUPS = {"fema": fema, "noaa": noaa, "census": census, "reference": reference}

if __name__ == "__main__":
    wanted = sys.argv[1:] or list(GROUPS)
    for g in wanted:
        GROUPS[g]()
    print("done")
