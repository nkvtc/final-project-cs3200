# Storm Damage and Disaster Aid Across U.S. Counties

CS3200 final project. A MySQL database that links NOAA storm damage records to FEMA disaster declarations and aid, plus Census county population and income, for all U.S. counties, 1998–2024.

**Team:** [Name 1], [Name 2], [Name 3], [Name 4]

## Questions
1. Which disaster types cause the most recorded damage, and which receive the most aid?
2. How much aid is given per dollar of damage, by disaster type, state, and region?
3. How many days pass between a disaster and its official declaration, and has this changed?
4. After adjusting for population, do lower-income or rural counties receive less aid for similar damage?
5. Are renters and homeowners approved for household aid at the same rate?

## Quick start (everything runs from VS Code, no MySQL Workbench needed)

You need Python 3.10+ and a running MySQL 8 server (the one installed for class is fine).

```bash
pip install -r requirements.txt
python scripts/download_data.py     # 1. download raw data (~670 MB, ~5 min)
python scripts/clean_data.py        # 2. clean it into data/processed/ (~1 min)
copy .env.example .env              # 3. then put your MySQL password in .env
python scripts/load_database.py     # 4. build the disaster_aid database in MySQL (~10 min)
streamlit run app/app.py            # 5. open the explorer at http://localhost:8501
python scripts/insights.py          # optional: rewrite docs/findings/ (findings and charts)
```

The explorer has four tabs. Sidebar filters (years, hazard type, state, declaration type) apply to all of them.
- **Disasters**: highest and lowest payout, highest and lowest proportion (aid per $1 of linked storm damage,
  or aid per resident), a map with one point per disaster sized by payout, and a sortable, searchable list.
  Click a row to see that disaster's aid by county, linked NOAA storm reports, and what the aid paid for.
- **Insights**: patterns and disparities between disaster scale and aid (hazard type, concentration,
  aid vs. damage, days to declare, income/rural, geography, renters vs. owners).
- **Query the database**: run any read-only SQL (presets come from `sql/analysis.sql`), download results as CSV.
- **Research questions**: one chart per question.
- **About the data**: how payout and proportions are calculated, caveats, table sizes.

## Getting the data

The raw data (~670 MB) is **not** in this repo. Everyone downloads it with one script. No API keys needed.

```bash
pip install -r requirements.txt
python scripts/download_data.py     # ~5 minutes; safe to re-run, skips files you already have
python scripts/check_data.py        # prints row counts so you can confirm it worked
```

You can download one group at a time: `python scripts/download_data.py fema` (or `noaa`, `census`, `reference`).

## What gets downloaded (`data/raw/`)

| Folder | File(s) | Rows | Size | Source |
|---|---|---|---|---|
| `fema/` | `DisasterDeclarationsSummaries.csv`: every disaster declaration, one row per county | 70,620 | 25 MB | [OpenFEMA](https://www.fema.gov/openfema-data-page/disaster-declarations-summaries-v2) |
| `fema/` | `PublicAssistanceFundedProjectsDetails.csv`: aid to local governments, one row per project (1998+) | 852,132 | 292 MB | [OpenFEMA](https://www.fema.gov/openfema-data-page/public-assistance-funded-projects-details-v2) |
| `fema/` | `HousingAssistanceOwners.csv` / `HousingAssistanceRenters.csv`: aid to households, by disaster and ZIP | 160,978 / 148,500 | 24 / 19 MB | [OpenFEMA](https://www.fema.gov/openfema-data-page/housing-assistance-program-data-owners-v2) |
| `noaa/` | `StormEvents_details-*.csv.gz`: every recorded storm event, one gzip file per year, 1998–2024 | 1,617,868 | 300 MB (compressed) | [NOAA NCEI Storm Events](https://www.ncei.noaa.gov/stormevents/) |
| `census/saipe/` | `estYYall.txt/.dat`: county median household income and poverty, one file per year | ~3,200/yr | 22 MB | [Census SAIPE](https://www.census.gov/programs-surveys/saipe.html) |
| `census/population/` | County population estimates (2000–2010, 2010–2020, 2020–2024) | ~3,200 each | 6 MB | [Census Population Estimates](https://www.census.gov/programs-surveys/popest.html) |
| `reference/` | `national_county2020.txt`: official county list and FIPS codes | | <1 MB | Census |
| `reference/` | `Ruralurbancontinuumcodes2023.csv`: rural/urban code per county | | <1 MB | [USDA ERS](https://www.ers.usda.gov/data-products/rural-urban-continuum-codes) |
| `reference/` | `zone_county_*.dbx`: maps NOAA weather zones to counties | 4,875 | <1 MB | [NWS](https://www.weather.gov/gis/ZoneCounty) |
| `reference/` | `cpi_u_monthly.csv`: monthly inflation index, to convert dollars to 2024 dollars | 324 | <1 MB | [BLS CPI](https://www.bls.gov/cpi/) |

## Known data-cleaning work (from `check_data.py`)
- **NOAA damage is text** like `"10.00K"` or `"1.5M"`, and **33% of events have no damage value**.
- **40% of NOAA events are recorded by weather zone, not county** (`CZ_TYPE = 'Z'`). Use the NWS zone-county file to map them.
- **NOAA has 56 event-type labels** (some are old spellings of the same type). These need to be grouped and mapped to FEMA incident types.
- **FEMA county codes are inconsistent**: unpadded codes, county names in the housing files, and `000` for statewide declarations. Standardize everything to a 5-digit FIPS (`state` + `county`).
- **SAIPE files are fixed-width text**, and 1998–2003 use `.dat` instead of `.txt`.
- FEMA files include declarations after 2024. Filter to 1998–2024 for the analysis.

## Key findings
Full write-up with charts in [docs/findings/findings.md](docs/findings/findings.md) (regenerate with `python scripts/insights.py`).
- $76B (15%) of recorded storm damage hit counties that got no disaster declaration that year.
- Only 41% of counties with over $100M of hail/wind-storm damage in a year got a declaration, vs. 100% for hurricanes and 99% for floods.
- Once declared, tornado-hit counties got $0.11 of aid per $1 of damage vs. $0.21 for hurricane counties.
- The top 1% of major disasters (14, all hurricanes) received 61% of all aid.
- Median time to declare a major disaster rose from 15 days (1998–2004) to 64 days (2020–24).
- For the same damage, lower-income and rural counties are declared more often, but declared rural counties get less aid per $1 of damage.

## Poster
The poster is built from letter-size pages that you print, cut out and glue onto a tri-fold board:
**`docs/poster/Poster_print_pages.pdf`**. Page 1 says where each piece goes. Print at 100% (actual size).

To change it, edit `docs/poster/print_pages.html` (group number and team names are on the title pages), then run
`python scripts/build_poster.py`. `python scripts/poster_maps.py` redraws the two full-page maps from the database.
Both need Microsoft Edge or Chrome and `pip install playwright`.

## Repo layout
```
scripts/
  download_data.py   download all raw data
  check_data.py      sanity-check the downloads
  clean_data.py      raw files -> one clean CSV per table (data/processed/)
  load_database.py   create the MySQL database and load everything
  insights.py        patterns/disparities -> docs/findings/ (also used by the app)
  poster_maps.py     full-page maps for the poster (from the database)
  build_poster.py    docs/poster/print_pages.html -> Poster_print_pages.pdf
  db.py              MySQL connection (reads .env)
sql/
  schema.sql         14 tables (MySQL 8)
  link_storms.sql    match storms to disaster declarations (same county + dates)
  views.sql          inflation-adjusted views (v_storm_damage, v_public_aid, v_household_aid, v_disaster_summary)
  summary.sql        CountyHazardYear reporting table used by the app's maps
app/app.py           Streamlit front end (disaster explorer + SQL query page)
docs/                proposal and progress report
data/raw/            downloaded files (git-ignored)
data/processed/      cleaned CSVs (git-ignored)
```

Notes on cleaning choices: county population estimates start in 2000, so 1998–1999 use the 2000 value.
Zone-based NOAA events are split evenly across the counties in the zone (88% of zone events map to a county).
Household aid is matched to counties by name (95% matched).

## Next steps
- [x] Download, clean and load all data into MySQL
- [x] Link storms to disasters, inflation-adjusted views, summary table
- [x] Front end: disaster explorer, map, SQL query page (app/app.py)
- [x] Final SQL queries per research question (in `sql/analysis.sql`)
- [x] Patterns and disparities for the poster (`scripts/insights.py`, `docs/findings/`)
- [ ] Check storm-disaster matching on known disasters
- [x] Poster (docs/poster/)
- [ ] Final report
