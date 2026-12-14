# Storm Damage and Disaster Aid Across U.S. Counties

CS3200 final project. A MySQL database that links NOAA storm damage records to FEMA disaster declarations and aid, plus Census county population and income, for all U.S. counties, 1998–2024.

**Team:** Jack Dushey, Nikita Kudrin, Akin Nayyar, Noah Torres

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

No MySQL installed? Run one in Docker instead, then put the same password in `.env`:

```bash
docker run -d --name disaster-mysql -e MYSQL_ROOT_PASSWORD=choose_a_password -p 3306:3306 -v disaster_mysql:/var/lib/mysql mysql:8.4
```

The volume keeps the loaded data, so the 10-minute load only has to run once. If the app says it can't reach MySQL,
the server is stopped: start it again (`docker start disaster-mysql`, after opening Docker Desktop).

The explorer has five tabs. Sidebar filters (years, hazard type, state, declaration type) apply to all of them.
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

## Database design

![Conceptual ER diagram (Chen notation)](docs/progress/er_diagram.png)

`sql/1_create_tables.sql` creates 14 tables (4.6M rows once loaded). **County is the hub**: NOAA, FEMA and Census data
all join on the 5-digit county FIPS code.

| Group | Tables | What they hold |
|---|---|---|
| Places | `State`, `County`, `CountyYear` | 56 states and territories, 3,247 counties, and each county's population, income and poverty rate per year |
| Lookups | `IncidentType`, `EventType`, `DamageCategory`, `Cpi` | FEMA incident types and their hazard group, NOAA's 56 event types mapped to FEMA incident types, Public Assistance work categories, the monthly inflation index |
| Storms (NOAA) | `StormEvent`, `StormEventCounty` | 1.56M storm reports and the counties each one affected |
| Disasters and aid (FEMA) | `Disaster`, `DisasterCounty`, `AidProject`, `HouseholdAid` | 3,508 declarations, the counties in each, 841K Public Assistance projects, and household aid by ZIP code and owner/renter |
| Bridge | `EventDisasterLink` | 137K storm-to-disaster matches |

- **Many-to-many relationships get their own table**: `StormEventCounty` (affects), `DisasterCounty` (covers) and
  `EventDisasterLink` (part of).
- **`EventDisasterLink` is derived, not downloaded.** `sql/2_link_storms.sql` links a storm to a disaster when the storm
  hit a county named in the declaration, started inside the declared incident period, and both are weather events.
  It has one row per storm, disaster and county, so it points at the two county tables rather than at `StormEvent` and
  `Disaster` directly.
- **`StormEvent` and `Disaster` also point straight at `State`.** The diagram leaves these two links out, but they are
  needed: about 5% of storms and 5% of disasters have no county rows (for example weather zones that could not be
  mapped to a county, and statewide declarations), so the state is their only location.
- **On top of the tables**: five views in `sql/3_views.sql` convert every dollar amount to 2024 dollars
  (`v_cpi_factor`, `v_storm_damage`, `v_public_aid`, `v_household_aid`, `v_disaster_summary`), and `sql/4_summary_table.sql`
  builds a 15th table, `CountyHazardYear` (totals per county, year and hazard), so the app's maps load instantly.

## How the numbers are defined
- **Aid (payout)** = FEMA Public Assistance (federal share of every funded project) + Housing Assistance approved for
  owners and renters, converted to 2024 dollars with the CPI-U for the declaration month.
- **Damage** = NOAA property damage in 2024 dollars. A storm recorded by weather zone has its damage split
  evenly across the counties in the zone.
- **Linked storm damage** (per disaster) = damage from storm reports in a declared county that started inside the
  disaster's incident period. Weather disasters only.
- **Declared** = a county counts as declared in a year if it was in *any* FEMA weather declaration that year. We do
  not require the disaster type to match the storm type, because the two agencies label the same event differently
  (Harvey's flooding is a "Flood" in NOAA but a "Hurricane" declaration in FEMA). Matching by type made 47% of damage
  look undeclared; the real figure is 15%.
- **Main hazard** of a county-year = the hazard that caused at least 80% of its damage.
- **Aid per $1 of damage** in the app counts only disasters with at least $1M of linked damage by default (adjustable
  in the sidebar); otherwise disasters with almost no recorded damage give absurd ratios.
- FEMA files the 9/11 attacks and a few other explosions as "Fire". `clean_data.py` relabels them "Explosion" so that
  the $8.3B of 9/11 aid to New York is not counted as wildfire aid.
- Aid does not include flood insurance (NFIP), private insurance, SBA loans or Hazard Mitigation grants.

## Key findings
Full write-up with charts in [docs/findings/findings.md](docs/findings/findings.md) (regenerate with `python scripts/insights.py`).
- $76B (15%) of recorded storm damage hit counties that got no disaster declaration that year.
- Only 41% of counties with over $100M of hail/wind-storm damage in a year got a declaration, vs. 100% for hurricanes and 99% for floods.
- Once declared, tornado-hit counties got $0.11 of aid per $1 of damage vs. $0.21 for hurricane counties.
- The top 1% of major disasters (14, all hurricanes) received 61% of all aid.
- In the 50 states, hurricane disasters got 70% of aid while their storms caused 50% of recorded damage. Among disasters with over $1B of damage, tornado disasters got a median 4¢ of aid per $1 vs. 38¢ for hurricanes (e.g. Illinois tornadoes 2013: $1.4B damage, $4M aid).
- Median time to declare a major disaster rose from 15 days (1998–2004) to 64 days (2020–24).
- For the same damage, lower-income and rural counties are declared more often, but declared rural counties get less aid per $1 of damage.

## Poster
The poster is built from letter-size pages that you print, cut out and glue onto a tri-fold board:
**`docs/poster/Poster_print_pages.pdf`**. A one-page landscape print-out of the four main conclusions is in `docs/poster/Conclusions_print.pdf`. The app's Insights tab (findings 1–6 with charts) is on one page in `docs/poster/Insights_print.pdf` (`python scripts/insights_print.py`, with the app running). Page 1 says where each piece goes. Print at 100% (actual size).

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
sql/  (run in this order)
  1_create_tables.sql      14 tables (MySQL 8)
  2_link_storms.sql        match storms to disaster declarations (same county + dates)
  3_views.sql              views in 2024 dollars
  4_summary_table.sql      CountyHazardYear totals used by the app
  5_stored_procedures.sql  to_2024_dollars(), disaster_report(), county_history()
  6_queries.sql            the 13 queries in the final report
  analysis.sql             extra queries that show up in the app's query tab
submission/          everything we turned in (report, queries and output, code, database backup)
app/app.py           Streamlit front end (disasters, insights, SQL query page, research questions, about)
.streamlit/          app theme
docs/
  proposal/          project proposal (HTML, Word, PDF)
  progress/          checkpoint 2 progress report and ER diagram
  findings/          findings write-up and charts (written by scripts/insights.py)
  poster/            print-and-cut poster pages, the poster's ER diagram and maps
.env.example         MySQL login template (copy to .env)
requirements.txt     Python packages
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
- [x] Final SQL queries (in `sql/6_queries.sql`)
- [x] Patterns and disparities for the poster (`scripts/insights.py`, `docs/findings/`)
- [ ] Check storm-disaster matching on known disasters
- [x] Poster (docs/poster/)
- [ ] Fill in team names and group number (top of this README, title pages in `docs/poster/print_pages.html`)
- [x] Final report (`submission/`)
