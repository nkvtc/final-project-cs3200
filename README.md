# Storm Damage and Disaster Aid Across U.S. Counties

CS3200 final project. A MySQL database that links NOAA storm damage records to FEMA disaster declarations and aid, plus Census county population and income, for all U.S. counties, 1998–2024.

**Team:** [Name 1], [Name 2], [Name 3], [Name 4]

## Questions
1. Which disaster types cause the most recorded damage, and which receive the most aid?
2. How much aid is given per dollar of damage, by disaster type, state, and region?
3. How many days pass between a disaster and its official declaration, and has this changed?
4. After adjusting for population, do lower-income or rural counties receive less aid for similar damage?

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

## Repo layout
```
scripts/
  download_data.py   download all raw data
  check_data.py      sanity-check the downloads
data/raw/            downloaded files (git-ignored)
data/processed/      cleaned files for MySQL (git-ignored)
```

## Next steps
- [ ] `sql/schema.sql`: create tables (County, CountyDemographics, StormEvent, Disaster, DisasterCounty, AidProject, HouseholdAid, EventDisasterLink)
- [ ] `scripts/clean_*.py`: clean each source into `data/processed/`
- [ ] Load into MySQL with `LOAD DATA INFILE`
- [ ] Analysis queries and charts
