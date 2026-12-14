"""cleans the raw files and makes one csv for each table in data/processed/

run after download_data.py:
    python scripts/clean_data.py

every county uses the 5 digit fips code (2 for the state, 3 for the county)
"""
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
OUT = ROOT / "data" / "processed"
FIRST_YEAR, LAST_YEAR = 1998, 2024

FEMA_REGION = {
    1: "CT ME MA NH RI VT", 2: "NJ NY PR VI", 3: "DE DC MD PA VA WV", 4: "AL FL GA KY MS NC SC TN",
    5: "IL IN MI MN OH WI", 6: "AR LA NM OK TX", 7: "IA KS MO NE", 8: "CO MT ND SD UT WY",
    9: "AZ CA HI NV GU AS MP", 10: "AK ID OR WA",
}
REGION_OF = {st: r for r, states in FEMA_REGION.items() for st in states.split()}

# fema's disaster types, put into bigger groups for the charts and maps
HAZARD_GROUP = {
    "Hurricane": "Tropical", "Tropical Storm": "Tropical", "Tropical Depression": "Tropical",
    "Typhoon": "Tropical", "Coastal Storm": "Tropical",
    "Flood": "Flood", "Dam/Levee Break": "Flood", "Mud/Landslide": "Flood",
    "Severe Storm": "Severe Storm", "Straight-Line Winds": "Severe Storm", "Tornado": "Tornado",
    "Winter Storm": "Winter", "Snowstorm": "Winter", "Severe Ice Storm": "Winter", "Freezing": "Winter",
    "Fire": "Fire", "Drought": "Drought",
    "Earthquake": "Geologic", "Tsunami": "Geologic", "Volcanic Eruption": "Geologic",
    "Biological": "Non-weather", "Chemical": "Non-weather", "Explosion": "Non-weather",
    "Fishing Losses": "Non-weather", "Human Cause": "Non-weather", "Terrorist": "Non-weather",
    "Toxic Substances": "Non-weather", "Other": "Non-weather",
}

# matches each noaa storm type to a fema type (None means fema doesn't have one)
EVENT_TO_INCIDENT = {
    "Hurricane (Typhoon)": "Hurricane", "Storm Surge/Tide": "Hurricane", "Marine Hurricane/Typhoon": "Hurricane",
    "Tropical Storm": "Tropical Storm", "Marine Tropical Storm": "Tropical Storm",
    "Tropical Depression": "Tropical Depression", "Marine Tropical Depression": "Tropical Depression",
    "Coastal Flood": "Coastal Storm", "High Surf": "Coastal Storm", "Lakeshore Flood": "Coastal Storm",
    "Seiche": "Coastal Storm", "Astronomical Low Tide": "Coastal Storm", "Sneakerwave": "Coastal Storm",
    "Rip Current": "Coastal Storm",
    "Flood": "Flood", "Flash Flood": "Flood", "Heavy Rain": "Flood", "Debris Flow": "Mud/Landslide",
    "Thunderstorm Wind": "Severe Storm", "Hail": "Severe Storm", "Lightning": "Severe Storm",
    "Funnel Cloud": "Severe Storm", "Dust Devil": "Severe Storm", "Dust Storm": "Severe Storm",
    "Waterspout": "Severe Storm", "Marine Thunderstorm Wind": "Severe Storm", "Marine Hail": "Severe Storm",
    "Marine Lightning": "Severe Storm",
    "High Wind": "Straight-Line Winds", "Strong Wind": "Straight-Line Winds",
    "Marine High Wind": "Straight-Line Winds", "Marine Strong Wind": "Straight-Line Winds",
    "Tornado": "Tornado",
    "Winter Storm": "Winter Storm", "Blizzard": "Winter Storm", "Heavy Snow": "Winter Storm",
    "Winter Weather": "Winter Storm", "Sleet": "Winter Storm", "Lake-Effect Snow": "Winter Storm",
    "Avalanche": "Winter Storm", "Ice Storm": "Severe Ice Storm",
    "Frost/Freeze": "Freezing", "Cold/Wind Chill": "Freezing", "Extreme Cold/Wind Chill": "Freezing",
    "Freezing Fog": "Freezing",
    "Drought": "Drought", "Wildfire": "Fire", "Dense Smoke": "Fire",
    "Tsunami": "Tsunami", "Volcanic Ash": "Volcanic Eruption", "Volcanic Ashfall": "Volcanic Eruption",
    "Dense Fog": None, "Marine Dense Fog": None, "Excessive Heat": None, "Heat": None, "Northern Lights": None,
}

DAMAGE_CATEGORIES = [
    ("A", "Debris Removal", "Emergency"),
    ("B", "Emergency Protective Measures", "Emergency"),
    ("C", "Roads and Bridges", "Permanent"),
    ("D", "Water Control Facilities", "Permanent"),
    ("E", "Buildings and Equipment", "Permanent"),
    ("F", "Utilities", "Permanent"),
    ("G", "Parks, Recreational Facilities, and Other", "Permanent"),
    ("I", "Building Code Management and Enforcement", "Permanent"),
    ("Z", "Management and Administrative Costs", "Administrative"),
]


def fips(state, county):
    """turns the state and county numbers into a 5 digit fips code"""
    return state.astype(int).astype(str).str.zfill(2) + county.astype(int).astype(str).str.zfill(3)


def save(df, name):
    OUT.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / f"{name}.csv", index=False)
    print(f"  {name:20} {len(df):>10,} rows")


# places

def places():
    ref = RAW / "reference"
    nc = pd.read_csv(ref / "national_county2020.txt", sep="|", dtype=str)
    states = (nc[["STATEFP", "STATE"]].drop_duplicates()
              .rename(columns={"STATEFP": "state_fips", "STATE": "state_abbr"}))
    states["fema_region"] = states.state_abbr.map(REGION_OF)
    states = states.dropna(subset=["fema_region"])
    states["fema_region"] = states.fema_region.astype(int)

    # start with the 2020 county list, then add any codes that only show up in the population files
    names = [nc.assign(county_fips=nc.STATEFP + nc.COUNTYFP)[["county_fips", "COUNTYNAME"]]
             .rename(columns={"COUNTYNAME": "county_name"})]
    for f in sorted((RAW / "census" / "population").glob("*.csv")):
        p = pd.read_csv(f, encoding="latin-1", dtype={"STATE": str, "COUNTY": str})
        p = p[p.COUNTY.astype(int) > 0]
        names.append(pd.DataFrame({"county_fips": fips(p.STATE, p.COUNTY), "county_name": p.CTYNAME}))
    counties = pd.concat(names).drop_duplicates("county_fips")  # keeps the 2020 name
    counties["state_fips"] = counties.county_fips.str[:2]
    counties = counties[counties.state_fips.isin(states.state_fips)]

    rucc = pd.read_csv(ref / "Ruralurbancontinuumcodes2023.csv", encoding="latin-1", dtype={"FIPS": str})
    rucc = rucc[rucc.Attribute == "RUCC_2023"][["FIPS", "Value"]]
    rucc.columns = ["county_fips", "rucc_code"]
    rucc["county_fips"] = rucc.county_fips.str.zfill(5)
    counties = counties.merge(rucc, how="left")
    counties["rucc_code"] = pd.to_numeric(counties.rucc_code, errors="coerce").astype("Int64")
    counties["is_rural"] = (counties.rucc_code >= 4).astype("Int64").where(counties.rucc_code.notna())

    names_by_fips = dict(zip(states.state_fips, states.state_abbr))
    state_names = (pd.read_csv(RAW / "census" / "population" / "co-est2024-alldata.csv", encoding="latin-1",
                               dtype={"STATE": str, "COUNTY": str})
                   .query("COUNTY == '000'")[["STATE", "STNAME"]])
    states = states.merge(state_names.rename(columns={"STATE": "state_fips", "STNAME": "state_name"}), how="left")
    territory = {"PR": "Puerto Rico", "VI": "U.S. Virgin Islands", "GU": "Guam",
                 "AS": "American Samoa", "MP": "Northern Mariana Islands"}
    states["state_name"] = states.state_name.fillna(states.state_abbr.map(territory))
    save(states[["state_fips", "state_abbr", "state_name", "fema_region"]], "state")
    save(counties[["county_fips", "state_fips", "county_name", "rucc_code", "is_rural"]], "county")
    return states, counties, names_by_fips


def county_years(counties):
    """population, income and poverty for each county each year"""
    pop_parts = []
    # 2010 and 2020 are in two files, so use the newer one
    for f in sorted((RAW / "census" / "population").glob("*.csv")):
        p = pd.read_csv(f, encoding="latin-1", dtype={"STATE": str, "COUNTY": str})
        p = p[p.COUNTY.astype(int) > 0]
        cols = [c for c in p.columns if re.fullmatch(r"POPESTIMATE\d{4}", c)]
        long = p.assign(county_fips=fips(p.STATE, p.COUNTY)).melt("county_fips", cols, "year", "population")
        long["year"] = long.year.str[-4:].astype(int)
        pop_parts.append(long)
    pop = pd.concat(pop_parts).drop_duplicates(["county_fips", "year"], keep="last")
    # population starts in 2000, so 1998 and 1999 just use the 2000 number
    early = pop[pop.year == 2000]
    pop = pd.concat([pop] + [early.assign(year=y) for y in (1998, 1999)])

    rows = []
    for f in sorted((RAW / "census" / "saipe").glob("est*all.*")):
        yy = int(f.name[3:5])
        year = 1900 + yy if yy > 50 else 2000 + yy
        for line in open(f, encoding="latin-1"):
            t = line.split()
            if len(t) < 21 or int(t[1]) == 0:  # county 0 is a state or national total, skip it
                continue
            rows.append((t[0].zfill(2) + t[1].zfill(3), year, t[5], t[20]))
    saipe = pd.DataFrame(rows, columns=["county_fips", "year", "poverty_rate", "median_household_inc"])
    for c in ["poverty_rate", "median_household_inc"]:
        saipe[c] = pd.to_numeric(saipe[c], errors="coerce")

    cy = pop.merge(saipe, how="outer", on=["county_fips", "year"])
    cy = cy[cy.year.between(FIRST_YEAR, LAST_YEAR) & cy.county_fips.isin(counties.county_fips)]
    cy["population"] = cy.population.astype("Int64")
    cy["median_household_inc"] = cy.median_household_inc.astype("Int64")
    save(cy[["county_fips", "year", "population", "median_household_inc", "poverty_rate"]], "county_year")


# lookups

def lookups():
    save(pd.DataFrame(list(HAZARD_GROUP.items()), columns=["incident_type", "hazard_group"]), "incident_type")
    save(pd.DataFrame(list(EVENT_TO_INCIDENT.items()), columns=["event_type", "incident_type"]), "event_type")
    save(pd.DataFrame(DAMAGE_CATEGORIES, columns=["category_code", "description", "work_type"]), "damage_category")
    save(pd.read_csv(RAW / "reference" / "cpi_u_monthly.csv"), "cpi")


# noaa storms

def parse_damage(s):
    """turns noaa's damage text into a number, like '10.00K' to 10000 (stays empty if it's missing)"""
    parts = s.astype(object).where(s.notna(), "").astype(str).str.strip().str.upper().str.extract(r"^([\d.]*)([HKMB]?)$")
    num = pd.to_numeric(parts[0], errors="coerce")
    num = num.where(parts[0] != "", 0.0)                      # sometimes it's just 'K' with no number, count that as 0
    mult = parts[1].map({"H": 1e2, "K": 1e3, "M": 1e6, "B": 1e9, "": 1.0}).astype(float)
    return (num * mult).where(s.notna()).round(2)


def noaa_date(ym, day, hhmm):
    t = hhmm.fillna(0).astype(int).astype(str).str.zfill(4)
    return pd.to_datetime(ym.astype(str) + day.astype(str).str.zfill(2) + t, format="%Y%m%d%H%M", errors="coerce")


def storms(counties, abbr_of):
    cols = ["EVENT_ID", "EPISODE_ID", "EVENT_TYPE", "STATE_FIPS", "CZ_TYPE", "CZ_FIPS",
            "BEGIN_YEARMONTH", "BEGIN_DAY", "BEGIN_TIME", "END_YEARMONTH", "END_DAY", "END_TIME",
            "DAMAGE_PROPERTY", "DAMAGE_CROPS", "DEATHS_DIRECT", "DEATHS_INDIRECT",
            "INJURIES_DIRECT", "INJURIES_INDIRECT", "MAGNITUDE", "TOR_F_SCALE", "BEGIN_LAT", "BEGIN_LON"]
    files = sorted((RAW / "noaa").glob("StormEvents_details-*.csv.gz"))
    n = pd.concat((pd.read_csv(f, usecols=cols, low_memory=False) for f in files), ignore_index=True)
    total = len(n)
    n = n.dropna(subset=["STATE_FIPS", "CZ_FIPS"])
    n = n[(n.CZ_TYPE != "M") & n.STATE_FIPS.astype(int).astype(str).str.zfill(2).isin(list(abbr_of))]  # no marine zones
    n = n.drop_duplicates("EVENT_ID")

    se = pd.DataFrame({
        "event_id": n.EVENT_ID,
        "episode_id": n.EPISODE_ID.astype("Int64"),
        "event_type": n.EVENT_TYPE,
        "state_fips": n.STATE_FIPS.astype(int).astype(str).str.zfill(2),
        "begin_date": noaa_date(n.BEGIN_YEARMONTH, n.BEGIN_DAY, n.BEGIN_TIME),
        "end_date": noaa_date(n.END_YEARMONTH, n.END_DAY, n.END_TIME),
        "damage_property": parse_damage(n.DAMAGE_PROPERTY),
        "damage_crops": parse_damage(n.DAMAGE_CROPS),
        "deaths": n.DEATHS_DIRECT.fillna(0) + n.DEATHS_INDIRECT.fillna(0),
        "injuries": n.INJURIES_DIRECT.fillna(0) + n.INJURIES_INDIRECT.fillna(0),
        "magnitude": n.MAGNITUDE,
        "tor_f_scale": n.TOR_F_SCALE,
        "begin_lat": n.BEGIN_LAT.where(n.BEGIN_LAT.between(-15, 72)).round(4),
        "begin_lon": n.BEGIN_LON.where(n.BEGIN_LON.between(-180, 180)).round(4),
    })
    se["end_date"] = se.end_date.fillna(se.begin_date)
    se = se.dropna(subset=["begin_date"])
    for c in ["deaths", "injuries"]:
        se[c] = se[c].astype(int)

    # figure out which counties each storm hit, zones use the weather service's zone to county file
    county_ev = n[n.CZ_TYPE == "C"]
    direct = pd.DataFrame({"event_id": county_ev.EVENT_ID, "county_fips": fips(county_ev.STATE_FIPS, county_ev.CZ_FIPS)})
    zc_file = next((RAW / "reference").glob("zone_county_*.dbx"))
    zc = pd.read_csv(zc_file, sep="|", header=None, dtype=str,
                     names=["state", "zone", "cwa", "name", "state_zone", "county", "fips", "tz", "fe", "lat", "lon"])
    zc = zc.assign(zone=zc.zone.astype(int))[["state", "zone", "fips"]].drop_duplicates()
    zone_ev = n[n.CZ_TYPE == "Z"].assign(state=lambda d: d.STATE_FIPS.astype(int).astype(str).str.zfill(2).map(abbr_of),
                                         zone=lambda d: d.CZ_FIPS.astype(int))
    zoned = zone_ev.merge(zc, on=["state", "zone"])[["EVENT_ID", "fips"]]
    zoned.columns = ["event_id", "county_fips"]
    sec = pd.concat([direct, zoned]).drop_duplicates()
    sec = sec[sec.county_fips.isin(counties.county_fips) & sec.event_id.isin(se.event_id)]
    # split the damage evenly between the counties
    sec = sec.merge(se[["event_id", "damage_property"]])
    sec["damage_share"] = (sec.damage_property / sec.groupby("event_id").event_id.transform("size")).round(2)
    sec = sec.drop(columns="damage_property")

    zone_ids = set(zone_ev.EVENT_ID)
    matched = sec.event_id.isin(zone_ids).groupby(sec.event_id).first().sum()
    print(f"  NOAA: {total:,} raw events, {len(se):,} land events kept; "
          f"{matched / max(len(zone_ids), 1):.0%} of zone events mapped to counties; "
          f"{se.damage_property.isna().mean():.0%} missing damage")
    save(se, "storm_event")
    save(sec, "storm_event_county")


# fema

def to_date(s):
    return pd.to_datetime(s, errors="coerce", utc=True).dt.strftime("%Y-%m-%d")


def flag(s):
    return s.astype(str).str.lower().isin(["1", "true", "1.0"]).astype(int)


def fema(states, counties):
    d = pd.read_csv(RAW / "fema" / "DisasterDeclarationsSummaries.csv", low_memory=False)
    d["state_fips"] = d.fipsStateCode.astype(int).astype(str).str.zfill(2)
    begin = pd.to_datetime(d.incidentBeginDate, errors="coerce", utc=True)
    declared = pd.to_datetime(d.declarationDate, errors="coerce", utc=True)
    d = d[(declared.dt.year >= FIRST_YEAR) & (begin.dt.year <= LAST_YEAR) & d.state_fips.isin(states.state_fips)]

    dis = d.groupby("disasterNumber").first().reset_index()
    disaster = pd.DataFrame({
        "disaster_number": dis.disasterNumber,
        "state_fips": dis.state_fips,
        "declaration_type": dis.declarationType,
        "incident_type": dis.incidentType,
        "title": dis.declarationTitle.str.strip().str.title(),
        "incident_begin": to_date(dis.incidentBeginDate),
        "incident_end": to_date(dis.incidentEndDate),
        "declaration_date": to_date(dis.declarationDate),
        "ia_declared": flag(dis.iaProgramDeclared) | flag(dis.ihProgramDeclared),
        "pa_declared": flag(dis.paProgramDeclared),
        "hm_declared": flag(dis.hmProgramDeclared),
    })
    # fema has 9/11 and a few explosions as "fire", so change those or they'd count as wildfires
    blast = (disaster.incident_type == "Fire") & disaster.title.str.contains("Explosion", case=False)
    disaster.loc[blast, "incident_type"] = "Explosion"
    save(disaster, "disaster")

    dc = pd.DataFrame({"disaster_number": d.disasterNumber, "county_fips": fips(d.fipsStateCode, d.fipsCountyCode)})
    dc = dc[(d.fipsCountyCode != 0).values & dc.county_fips.isin(counties.county_fips)].drop_duplicates()
    save(dc, "disaster_county")

    # aid to local governments
    pa = pd.read_csv(RAW / "fema" / "PublicAssistanceFundedProjectsDetails.csv", low_memory=False)
    pa = pa[pa.disasterNumber.isin(disaster.disaster_number)]
    cf = fips(pa.stateNumberCode, pa.countyCode)
    aid = pd.DataFrame({
        "disaster_number": pa.disasterNumber,
        "pw_number": pa.pwNumber,
        "applicant_id": pa.applicantId,
        "county_fips": cf.where((pa.countyCode != 0) & cf.isin(counties.county_fips)),
        "category_code": pa.damageCategoryCode.str[0],
        "project_size": pa.projectSize,
        "project_amount": pa.projectAmount.round(2),
        "federal_share": pa.federalShareObligated.round(2),
        "first_obligated": to_date(pa.firstObligationDate),
    }).drop_duplicates(["disaster_number", "pw_number", "applicant_id"])
    print(f"  PA projects with a county: {aid.county_fips.notna().mean():.0%} (rest are statewide)")
    save(aid, "aid_project")

    # aid to households, this file only has county names so we match by name
    c = counties.assign(state_abbr=counties.state_fips.map(dict(zip(states.state_fips, states.state_abbr))))
    split = c.county_name.str.extract(r"^(.*?)\s*(County|Parish|Borough|Census Area|City and Borough|"
                                      r"Municipality|Municipio|city|Planning Region)?$")
    c["name_key"] = split[0].str.lower().str.replace(r"[^a-z]", "", regex=True)
    c["type_key"] = split[1].fillna("").str.lower()
    by_type = c.drop_duplicates(["state_abbr", "name_key", "type_key"])
    by_name = c[~c.duplicated(["state_abbr", "name_key"], keep=False)]  # only use names that show up once in a state

    parts = []
    for tenure, f in [("Owner", "HousingAssistanceOwners.csv"), ("Renter", "HousingAssistanceRenters.csv")]:
        h = pd.read_csv(RAW / "fema" / f, low_memory=False)
        m = h.county.astype(str).str.extract(r"^(.*?)\s*(?:\((.*)\))?$")
        h["name_key"] = m[0].str.lower().str.replace(r"[^a-z]", "", regex=True)
        h["type_key"] = m[1].fillna("").str.lower()
        h = h.merge(by_type[["state_abbr", "name_key", "type_key", "county_fips"]], how="left",
                    left_on=["state", "name_key", "type_key"], right_on=["state_abbr", "name_key", "type_key"])
        fill = h[["state", "name_key"]].merge(by_name[["state_abbr", "name_key", "county_fips"]], how="left",
                                              left_on=["state", "name_key"], right_on=["state_abbr", "name_key"])
        h["county_fips"] = h.county_fips.fillna(pd.Series(fill.county_fips.values, index=h.index))
        parts.append(pd.DataFrame({
            "disaster_number": h.disasterNumber,
            "county_fips": h.county_fips,
            "zip_code": pd.to_numeric(h.zipCode, errors="coerce").astype("Int64").astype(str).str.zfill(5),
            "tenure": tenure,
            "valid_registrations": h.validRegistrations,
            "total_inspected": h.totalInspected,
            "approved_count": h.approvedForFemaAssistance,
            "total_approved_amount": h.totalApprovedIhpAmount,
            "repair_replace_amount": h.repairReplaceAmount,
            "rental_amount": h.rentalAmount,
            "other_needs_amount": h.otherNeedsAmount,
        }))
    ha = pd.concat(parts)
    ha = ha[ha.disaster_number.isin(disaster.disaster_number) & ha.zip_code.str.fullmatch(r"\d{5}", na=False)]
    money = ["total_approved_amount", "repair_replace_amount", "rental_amount", "other_needs_amount"]
    ha[money] = ha[money].fillna(0).round(2)
    counts = ["valid_registrations", "total_inspected", "approved_count"]
    ha[counts] = ha[counts].fillna(0).astype(int)
    print(f"  Household aid rows matched to a county: {ha.county_fips.notna().mean():.0%}")
    save(ha, "household_aid")


if __name__ == "__main__":
    print("Places")
    states, counties, abbr_of = places()
    county_years(counties)
    print("Lookups")
    lookups()
    print("NOAA storms (takes a minute)")
    storms(counties, abbr_of)
    print("FEMA")
    fema(states, counties)
    print(f"done -> {OUT.relative_to(ROOT)}")
