"""Quick sanity check of everything in data/raw/: row counts, columns, date ranges.

Run from the repo root after download_data.py:
    python scripts/check_data.py
"""
from pathlib import Path

import pandas as pd

RAW = Path(__file__).resolve().parents[1] / "data" / "raw"


def show(name, df, date_col=None):
    rng = ""
    if date_col:
        d = pd.to_datetime(df[date_col], errors="coerce", utc=True)
        rng = f"  {date_col}: {d.min():%Y-%m-%d} to {d.max():%Y-%m-%d}"
    print(f"{name:42} {len(df):>10,} rows  {df.shape[1]:>3} cols{rng}")


fema = RAW / "fema"
show("FEMA declarations", pd.read_csv(fema / "DisasterDeclarationsSummaries.csv", low_memory=False), "declarationDate")
show("FEMA public assistance projects", pd.read_csv(fema / "PublicAssistanceFundedProjectsDetails.csv", low_memory=False), "declarationDate")
show("FEMA housing assistance (owners)", pd.read_csv(fema / "HousingAssistanceOwners.csv", low_memory=False))
show("FEMA housing assistance (renters)", pd.read_csv(fema / "HousingAssistanceRenters.csv", low_memory=False))

noaa_files = sorted((RAW / "noaa").glob("StormEvents_details-*.csv.gz"))
cols = ["EVENT_ID", "STATE_FIPS", "CZ_TYPE", "CZ_FIPS", "EVENT_TYPE", "BEGIN_DATE_TIME", "DAMAGE_PROPERTY"]
noaa = pd.concat(pd.read_csv(f, usecols=cols, low_memory=False) for f in noaa_files)
show(f"NOAA storm events ({len(noaa_files)} yearly files)", noaa)
print(f"{'':42} zone-based (CZ_TYPE=Z) share: {(noaa.CZ_TYPE == 'Z').mean():.0%}, "
      f"missing damage: {noaa.DAMAGE_PROPERTY.isna().mean():.0%}, event types: {noaa.EVENT_TYPE.nunique()}")

saipe = sorted((RAW / "census" / "saipe").glob("est*all.*"))
print(f"{'Census SAIPE income/poverty':42} {len(saipe)} yearly files ({saipe[0].name} .. {saipe[-1].name})")
for f in sorted((RAW / "census" / "population").glob("*.csv")):
    show(f"Census population {f.stem}", pd.read_csv(f, encoding="latin-1", low_memory=False))
ref = RAW / "reference"
show("USDA rural-urban codes 2023", pd.read_csv(ref / "Ruralurbancontinuumcodes2023.csv", encoding="latin-1"))
show("BLS CPI-U monthly", pd.read_csv(ref / "cpi_u_monthly.csv"))
zc = next(ref.glob("zone_county_*.dbx"))
show(f"NWS zone-county map ({zc.name})", pd.read_csv(zc, sep="|", header=None))
