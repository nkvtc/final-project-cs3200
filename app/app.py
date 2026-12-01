"""Storm Damage & Disaster Aid Explorer: a small front end over the MySQL database.

Run from the repo root (after load_database.py):
    streamlit run app/app.py
"""
import json
import sys
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from db import ROOT, connect  # noqa: E402

st.set_page_config(page_title="Disaster Aid Explorer", page_icon="🌀", layout="wide")

HAZARD_COLORS = {
    "Tropical": "#1f77b4", "Flood": "#17becf", "Severe Storm": "#9467bd", "Tornado": "#d62728",
    "Winter": "#7f7f7f", "Fire": "#ff7f0e", "Drought": "#bcbd22", "Geologic": "#8c564b",
    "Non-weather": "#e377c2", "Other weather": "#c7c7c7",
}


# ------------------------------------------------------------------ helpers

@st.cache_resource
def get_conn():
    return connect()


@st.cache_data(show_spinner=False)
def q(sql, params=()):
    conn = get_conn()
    conn.ping(reconnect=True)
    cur = conn.cursor()
    cur.execute(sql, params)
    df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    cur.close()
    for c in df.columns:  # MySQL DECIMAL comes back as Decimal objects
        if df[c].dtype == object and len(df) and df[c].map(lambda v: hasattr(v, "as_tuple")).any():
            df[c] = df[c].astype(float)
    return df


@st.cache_data
def counties_geojson():
    return json.load(open(ROOT / "data" / "raw" / "reference" / "geojson-counties-fips.json"))


def money(x):
    if pd.isna(x):
        return "n/a"
    for div, unit in [(1e9, "B"), (1e6, "M"), (1e3, "K")]:
        if abs(x) >= div:
            return f"${x / div:,.1f}{unit}"
    return f"${x:,.0f}"


def in_list(values):
    return ", ".join(["%s"] * len(values))


# ------------------------------------------------------------------ sidebar filters

st.sidebar.title("🌀 Disaster Aid Explorer")
st.sidebar.caption("NOAA storm damage vs. FEMA aid, every U.S. county, 1998–2024. "
                   "All dollars are adjusted to 2024 dollars.")
years = st.sidebar.slider("Years", 1998, 2024, (1998, 2024))
all_groups = q("SELECT DISTINCT hazard_group FROM CountyHazardYear ORDER BY 1").hazard_group.tolist()
default = [g for g in all_groups if g not in ("Non-weather", "Geologic", "Other weather")]
groups = st.sidebar.multiselect("Hazard types", all_groups, default=default)
if not groups:
    st.warning("Pick at least one hazard type.")
    st.stop()
st.sidebar.markdown("---")
st.sidebar.caption("Data: NOAA Storm Events, OpenFEMA, U.S. Census (SAIPE, population), USDA, BLS CPI.")

filt = f"year BETWEEN %s AND %s AND hazard_group IN ({in_list(groups)})"
fparams = (years[0], years[1], *groups)

tab_map, tab_county, tab_disaster, tab_q = st.tabs(
    ["🗺️ National map", "🔎 County lookup", "🌪️ Disaster lookup", "📊 Research questions"])


@st.cache_data(show_spinner="Adding up county totals...")
def county_totals(filt, fparams, y0, y1):
    df = q(f"""
        SELECT t.county_fips, c.county_name, s.state_abbr, c.rucc_code,
               SUM(storm_events) AS storm_events, SUM(storm_damage) AS storm_damage,
               SUM(storm_deaths) AS storm_deaths, SUM(disasters) AS disasters,
               SUM(public_aid) AS public_aid, SUM(household_aid) AS household_aid
        FROM CountyHazardYear t
        JOIN County c ON c.county_fips = t.county_fips
        JOIN State s  ON s.state_fips = c.state_fips
        WHERE {filt}
        GROUP BY t.county_fips, c.county_name, s.state_abbr, c.rucc_code""", fparams)
    pop = q("""SELECT county_fips, AVG(population) AS population, AVG(median_household_inc) AS income
               FROM CountyYear WHERE year BETWEEN %s AND %s GROUP BY county_fips""", (y0, y1))
    df = df.merge(pop, how="left")
    df["total_aid"] = df.public_aid + df.household_aid
    df["aid_per_person"] = df.total_aid / df.population
    df["aid_per_damage"] = df.total_aid / df.storm_damage.where(df.storm_damage > 0)
    df["label"] = df.county_name + ", " + df.state_abbr
    return df


totals = county_totals(filt, fparams, *years)

# ------------------------------------------------------------------ tab 1: national map

with tab_map:
    metrics = {
        "Total FEMA aid": ("total_aid", True),
        "Storm damage (NOAA)": ("storm_damage", True),
        "Aid per resident": ("aid_per_person", True),
        "Aid per $1 of storm damage": ("aid_per_damage", True),
        "Disaster declarations": ("disasters", False),
        "Storm deaths": ("storm_deaths", False),
    }
    c1, c2 = st.columns([3, 1])
    choice = c1.radio("Color counties by", list(metrics), horizontal=True)
    col, log = metrics[choice]
    d = totals[totals[col].notna() & (totals[col] > 0)].copy()

    k = st.columns(4)
    k[0].metric("Storm damage", money(totals.storm_damage.sum()))
    k[1].metric("FEMA aid", money(totals.total_aid.sum()))
    k[2].metric("Aid per $1 damage", f"${totals.total_aid.sum() / max(totals.storm_damage.sum(), 1):.2f}")
    k[3].metric("Counties with a declaration", f"{(totals.disasters > 0).sum():,}")

    if d.empty:
        st.info("No data for these filters.")
    else:
        import numpy as np
        d["color"] = np.log10(d[col].clip(lower=d[col][d[col] > 0].min())) if log else d[col]
        is_money = col in ("total_aid", "storm_damage", "aid_per_person", "aid_per_damage")
        d["value"] = d[col].map(money) if is_money else d[col].map("{:,.0f}".format)
        fig = px.choropleth_map(
            d, geojson=counties_geojson(), locations="county_fips", color="color",
            color_continuous_scale="Inferno_r" if "aid" in col else "YlOrRd",
            hover_name="label", hover_data={"value": True, "color": False, "county_fips": False},
            map_style="carto-positron", zoom=3.1, center={"lat": 38.5, "lon": -96}, opacity=0.8, height=620)
        if log:
            lo, hi = int(np.floor(d.color.min())), int(np.ceil(d.color.max()))
            ticks = list(range(lo, hi + 1))
            labels = [money(10 ** t) if is_money and col != "aid_per_damage" else f"{10 ** t:g}" for t in ticks]
            if col == "aid_per_damage":
                labels = [f"${10 ** t:g}" for t in ticks]
            fig.update_coloraxes(colorbar=dict(title=choice, tickvals=ticks, ticktext=labels))
        else:
            fig.update_coloraxes(colorbar=dict(title=choice))
        fig.update_layout(margin=dict(l=0, r=0, t=0, b=0))
        st.plotly_chart(fig, width="stretch")

        top = d.nlargest(10, col)[["label", "value", "disasters", "population"]]
        top.columns = ["County", choice, "Declarations", "Avg. population"]
        top["Avg. population"] = top["Avg. population"].map(lambda v: f"{v:,.0f}" if pd.notna(v) else "")
        if col == "aid_per_damage":
            st.caption("Aid per $1 of damage is very large in counties with little recorded damage, "
                       "so compare it across groups (Research questions tab) rather than single counties.")
        st.subheader(f"Top 10 counties: {choice.lower()}")
        st.dataframe(top, hide_index=True, width="stretch")

# ------------------------------------------------------------------ tab 2: county lookup

with tab_county:
    states = q("SELECT state_fips, state_abbr, state_name FROM State ORDER BY state_name")
    c1, c2 = st.columns(2)
    st_name = c1.selectbox("State", states.state_name, index=int((states.state_abbr == "FL").idxmax()))
    st_fips = states.loc[states.state_name == st_name, "state_fips"].iloc[0]
    counties = q("SELECT county_fips, county_name, rucc_code FROM County WHERE state_fips = %s ORDER BY county_name",
                 (st_fips,))
    default_i = int((counties.county_name == "Lee County").idxmax()) if (counties.county_name == "Lee County").any() else 0
    cname = c2.selectbox("County", counties.county_name, index=default_i)
    cf = counties.loc[counties.county_name == cname, "county_fips"].iloc[0]

    row = totals[totals.county_fips == cf]
    info = q("""SELECT population, median_household_inc, poverty_rate FROM CountyYear
                WHERE county_fips = %s ORDER BY year DESC LIMIT 1""", (cf,))
    rucc = counties.loc[counties.county_fips == cf, "rucc_code"].iloc[0]
    k = st.columns(6)
    get = (lambda c: row[c].iloc[0]) if len(row) else (lambda c: 0)
    k[0].metric("Declarations", f"{int(get('disasters'))}")
    k[1].metric("Storm damage", money(get("storm_damage")))
    k[2].metric("FEMA aid", money(get("total_aid")))
    k[3].metric("Aid per resident", money(get("total_aid") / info.population.iloc[0]) if len(info) and info.population.iloc[0] else "n/a")
    k[4].metric("Median income", money(info.median_household_inc.iloc[0]) if len(info) else "n/a")
    k[5].metric("Rural-urban code", f"{rucc} ({'rural' if pd.notna(rucc) and rucc >= 4 else 'metro'})" if pd.notna(rucc) else "n/a")

    left, right = st.columns([3, 2])
    yearly = q(f"""SELECT year, SUM(storm_damage) AS damage, SUM(public_aid + household_aid) AS aid
                   FROM CountyHazardYear WHERE county_fips = %s AND {filt} GROUP BY year ORDER BY year""",
               (cf, *fparams))
    fig = go.Figure()
    fig.add_bar(x=yearly.year, y=yearly.damage, name="Storm damage", marker_color="#d62728")
    fig.add_bar(x=yearly.year, y=yearly.aid, name="FEMA aid", marker_color="#1f77b4")
    fig.update_layout(barmode="group", height=380, title=f"{cname}: damage vs. aid by year",
                      yaxis_title="2024 dollars", legend=dict(orientation="h", y=1.1), margin=dict(t=60))
    left.plotly_chart(fig, width="stretch")

    pts = q(f"""SELECT se.event_type, se.begin_date, se.begin_lat AS lat, se.begin_lon AS lon,
                       COALESCE(se.damage_property, 0) AS damage, it.hazard_group
                FROM StormEventCounty sec
                JOIN StormEvent se ON se.event_id = sec.event_id
                JOIN EventType et ON et.event_type = se.event_type
                LEFT JOIN IncidentType it ON it.incident_type = et.incident_type
                WHERE sec.county_fips = %s AND se.begin_lat IS NOT NULL
                  AND YEAR(se.begin_date) BETWEEN %s AND %s""", (cf, *years))
    pts["hazard_group"] = pts.hazard_group.fillna("Other weather")
    pts = pts[pts.hazard_group.isin(groups)]
    if len(pts):
        pts["size"] = (pts.damage + 1) ** 0.25
        pts["Damage"] = pts.damage.map(money)
        fig = px.scatter_map(pts, lat="lat", lon="lon", color="hazard_group", size="size", size_max=18,
                             color_discrete_map=HAZARD_COLORS, hover_name="event_type",
                             hover_data={"begin_date": True, "Damage": True, "size": False, "lat": False, "lon": False,
                                         "hazard_group": False},
                             map_style="carto-darkmatter", zoom=7, height=380, title="Where storms hit")
        fig.update_layout(margin=dict(l=0, r=0, t=40, b=0), legend_title_text="")
        right.plotly_chart(fig, width="stretch")
    else:
        right.info("No mapped storm locations for these filters.")

    st.subheader("Disaster declarations that included this county")
    dis = q(f"""SELECT d.disaster_number AS `#`, d.title AS Title, d.incident_type AS Type,
                       d.incident_begin AS Began, DATEDIFF(d.declaration_date, d.incident_begin) AS `Days to declare`,
                       (SELECT COALESCE(SUM(federal_share_2024), 0) FROM v_public_aid p
                         WHERE p.disaster_number = d.disaster_number AND p.county_fips = %s) AS `Public aid here`,
                       (SELECT COALESCE(SUM(approved_2024), 0) FROM v_household_aid h
                         WHERE h.disaster_number = d.disaster_number AND h.county_fips = %s) AS `Household aid here`
                FROM DisasterCounty dc JOIN Disaster d ON d.disaster_number = dc.disaster_number
                JOIN IncidentType it ON it.incident_type = d.incident_type
                WHERE dc.county_fips = %s AND YEAR(d.incident_begin) BETWEEN %s AND %s
                  AND it.hazard_group IN ({in_list(groups)})
                ORDER BY d.incident_begin DESC""", (cf, cf, cf, *years, *groups))
    for c in ["Public aid here", "Household aid here"]:
        dis[c] = dis[c].map(money)
    st.dataframe(dis, hide_index=True, width="stretch")

# ------------------------------------------------------------------ tab 3: disaster lookup

with tab_disaster:
    dlist = q(f"""SELECT d.disaster_number, d.title, s.state_abbr, YEAR(d.incident_begin) AS yr, d.incident_type,
                         (SELECT COALESCE(SUM(federal_share), 0) FROM AidProject a WHERE a.disaster_number = d.disaster_number) AS pa
                  FROM Disaster d JOIN State s ON s.state_fips = d.state_fips
                  JOIN IncidentType it ON it.incident_type = d.incident_type
                  WHERE YEAR(d.incident_begin) BETWEEN %s AND %s AND it.hazard_group IN ({in_list(groups)})
                  ORDER BY pa DESC""", (*years, *groups))
    if dlist.empty:
        st.info("No disasters for these filters.")
    else:
        dlist["label"] = (dlist.title + " — " + dlist.state_abbr + " " + dlist.yr.astype(str)
                          + "  (#" + dlist.disaster_number.astype(str) + ")")
        st.caption("Sorted by total public aid. Type to search, e.g. 'Ian', 'Katrina', 'Harvey', 'Tornado'.")
        pick = st.selectbox("Disaster", dlist.label)
        dn = int(dlist.loc[dlist.label == pick, "disaster_number"].iloc[0])
        s = q("SELECT * FROM v_disaster_summary WHERE disaster_number = %s", (dn,)).iloc[0]
        link = q("""SELECT COUNT(DISTINCT l.event_id) AS events, COALESCE(SUM(sec.damage_share), 0) AS damage
                    FROM EventDisasterLink l
                    JOIN StormEventCounty sec ON sec.event_id = l.event_id AND sec.county_fips = l.county_fips
                    WHERE l.disaster_number = %s""", (dn,)).iloc[0]
        k = st.columns(6)
        k[0].metric("Type", s.incident_type)
        k[1].metric("Days to declare", int(s.days_to_declare))
        k[2].metric("Counties", int(s.counties))
        k[3].metric("Public aid", money(s.public_aid_2024))
        k[4].metric("Household aid", money(s.household_aid_2024))
        k[5].metric("Linked storm damage", money(link.damage), f"{int(link.events)} NOAA events", delta_color="off")

        by_county = q("""SELECT dc.county_fips, c.county_name,
                                COALESCE((SELECT SUM(federal_share_2024) FROM v_public_aid p
                                  WHERE p.disaster_number = dc.disaster_number AND p.county_fips = dc.county_fips), 0)
                              + COALESCE((SELECT SUM(approved_2024) FROM v_household_aid h
                                  WHERE h.disaster_number = dc.disaster_number AND h.county_fips = dc.county_fips), 0) AS aid
                         FROM DisasterCounty dc JOIN County c ON c.county_fips = dc.county_fips
                         WHERE dc.disaster_number = %s""", (dn,))
        events = q("""SELECT se.event_type, se.begin_date, se.begin_lat AS lat, se.begin_lon AS lon,
                             COALESCE(se.damage_property, 0) AS damage
                      FROM EventDisasterLink l JOIN StormEvent se ON se.event_id = l.event_id
                      WHERE l.disaster_number = %s AND se.begin_lat IS NOT NULL
                      GROUP BY se.event_id""", (dn,))
        left, right = st.columns([3, 2])
        if len(by_county):
            by_county["Aid"] = by_county.aid.map(money)
            fig = px.choropleth_map(by_county, geojson=counties_geojson(), locations="county_fips", color="aid",
                                    color_continuous_scale="Blues", hover_name="county_name",
                                    hover_data={"Aid": True, "aid": False, "county_fips": False},
                                    map_style="carto-darkmatter", opacity=0.75, height=520)
            if len(events):
                events["Damage"] = events.damage.map(money)
                fig.add_trace(go.Scattermap(
                    lat=events.lat, lon=events.lon, mode="markers", name="NOAA storm reports",
                    marker=dict(size=(events.damage + 1) ** 0.22 + 4, color="#ff4b4b", opacity=0.8),
                    text=events.event_type + "<br>" + events.begin_date.astype(str) + "<br>" + events.Damage,
                    hoverinfo="text"))
            fig.update_layout(map_center={"lat": float(pd.concat([events.lat, pd.Series(dtype=float)]).mean())
                                          if len(events) else 38.5,
                                          "lon": float(events.lon.mean()) if len(events) else -96},
                              map_zoom=5.5 if len(events) else 3, margin=dict(l=0, r=0, t=0, b=0),
                              coloraxis_colorbar=dict(title="Aid"), legend=dict(y=0.02, x=0.01))
            left.plotly_chart(fig, width="stretch")
            left.caption("Blue = FEMA aid per county. Red dots = NOAA storm reports linked to this disaster.")

        cats = q("""SELECT dcat.description AS category, SUM(a.federal_share) AS amount
                    FROM AidProject a JOIN DamageCategory dcat ON dcat.category_code = a.category_code
                    WHERE a.disaster_number = %s GROUP BY dcat.description ORDER BY amount DESC""", (dn,))
        if len(cats):
            fig = px.pie(cats, names="category", values="amount", hole=0.55, title="What public aid paid for")
            fig.update_layout(height=300, margin=dict(t=40, b=0, l=0, r=0), legend=dict(font=dict(size=10)))
            right.plotly_chart(fig, width="stretch")
        ten = q("""SELECT tenure, SUM(valid_registrations) AS applied, SUM(approved_count) AS approved
                   FROM HouseholdAid WHERE disaster_number = %s GROUP BY tenure""", (dn,))
        if len(ten):
            ten["Approval rate"] = ten.approved / ten.applied
            fig = px.bar(ten, x="tenure", y="Approval rate", text=ten["Approval rate"].map("{:.0%}".format),
                         color="tenure", color_discrete_sequence=["#1f77b4", "#ff7f0e"],
                         title="Households approved for aid")
            fig.update_layout(height=230, showlegend=False, yaxis_tickformat=".0%", margin=dict(t=40, b=0),
                              xaxis_title="")
            right.plotly_chart(fig, width="stretch")

# ------------------------------------------------------------------ tab 4: research questions

with tab_q:
    st.subheader("1. Which disaster types cause the most damage, and which get the most aid?")
    q1 = q(f"""SELECT hazard_group, SUM(storm_damage) AS damage, SUM(public_aid + household_aid) AS aid
               FROM CountyHazardYear WHERE {filt} GROUP BY hazard_group""", fparams)
    q1m = q1.melt("hazard_group", ["damage", "aid"], "measure", "dollars")
    q1m["measure"] = q1m.measure.map({"damage": "Storm damage (NOAA)", "aid": "FEMA aid"})
    fig = px.bar(q1m, y="hazard_group", x="dollars", color="measure", barmode="group", orientation="h",
                 color_discrete_sequence=["#d62728", "#1f77b4"], labels={"hazard_group": "", "dollars": "2024 dollars"})
    fig.update_layout(height=380, legend_title_text="", yaxis={"categoryorder": "total ascending"})
    st.plotly_chart(fig, width="stretch")

    st.subheader("2. How much aid is given per dollar of damage, by state?")
    q2 = q(f"""SELECT s.state_abbr, SUM(t.storm_damage) AS damage, SUM(t.public_aid + t.household_aid) AS aid
               FROM CountyHazardYear t JOIN County c ON c.county_fips = t.county_fips
               JOIN State s ON s.state_fips = c.state_fips
               WHERE {filt.replace('year', 't.year').replace('hazard_group', 't.hazard_group')}
               GROUP BY s.state_abbr HAVING damage > 0""", fparams)
    q2["aid_per_dollar"] = q2.aid / q2.damage
    fig = px.choropleth(q2, locations="state_abbr", locationmode="USA-states", color="aid_per_dollar",
                        scope="usa", color_continuous_scale="Viridis", range_color=(0, q2.aid_per_dollar.quantile(0.9)),
                        labels={"aid_per_dollar": "Aid per $1"}, hover_data={"damage": ":$,.0f", "aid": ":$,.0f"})
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=0, b=0))
    st.plotly_chart(fig, width="stretch")

    st.subheader("3. How long does it take for a disaster to be declared?")
    q3 = q(f"""SELECT YEAR(incident_begin) AS year, days_to_declare FROM v_disaster_summary
               WHERE declaration_type = 'DR' AND YEAR(incident_begin) BETWEEN %s AND %s
                 AND hazard_group IN ({in_list(groups)}) AND days_to_declare >= 0""", (*years, *groups))
    q3y = q3.groupby("year").days_to_declare.median().reset_index()
    fig = px.line(q3y, x="year", y="days_to_declare", markers=True,
                  labels={"days_to_declare": "Median days to declare (major disasters)"})
    fig.update_layout(height=320)
    st.plotly_chart(fig, width="stretch")

    st.subheader("4. Do lower-income or rural counties get less aid for similar damage?")
    d = totals[(totals.storm_damage > 0) & totals.income.notna()].copy()
    d["Income group"] = pd.qcut(d.income, 5, labels=["Lowest 20%", "Low", "Middle", "High", "Highest 20%"])
    d["Area"] = d.rucc_code.map(lambda r: "Rural" if pd.notna(r) and r >= 4 else "Metro")
    q4 = d.groupby(["Income group", "Area"], observed=True)[["total_aid", "storm_damage"]].sum().reset_index()
    q4["Aid per $1 of damage"] = q4.total_aid / q4.storm_damage
    fig = px.bar(q4, x="Income group", y="Aid per $1 of damage", color="Area", barmode="group",
                 color_discrete_sequence=["#2ca02c", "#8c564b"], text=q4["Aid per $1 of damage"].map("${:.2f}".format))
    fig.update_layout(height=360)
    st.plotly_chart(fig, width="stretch")
    st.caption("Counties grouped by median household income (fifths). Descriptive only: aid also depends on "
               "insurance, damage to public buildings, and how complete NOAA damage estimates are.")

    st.subheader("5. Are renters and homeowners approved at the same rate?")
    q5 = q(f"""SELECT year, tenure, SUM(valid_registrations) AS applied, SUM(approved_count) AS approved
               FROM v_household_aid WHERE year BETWEEN %s AND %s AND hazard_group IN ({in_list(groups)})
               GROUP BY year, tenure""", (*years, *groups))
    q5["Approval rate"] = q5.approved / q5.applied
    fig = px.line(q5, x="year", y="Approval rate", color="tenure", markers=True,
                  color_discrete_sequence=["#1f77b4", "#ff7f0e"])
    fig.update_layout(height=320, yaxis_tickformat=".0%", legend_title_text="")
    st.plotly_chart(fig, width="stretch")
