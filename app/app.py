"""Disaster Aid Explorer: a small front end over the disaster_aid MySQL database.

Run from the repo root (after load_database.py):
    streamlit run app/app.py
"""
import json
import re
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import plotly.io as pio
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from db import ROOT, connect  # noqa: E402
import insights  # noqa: E402

st.set_page_config(page_title="Disaster Aid Explorer", layout="wide")

# ------------------------------------------------------------------ look and feel

INK, INK_2, RULE, PAPER = "#191919", "#666666", "#dedbd3", "#fbfaf8"
BLUE, ORANGE, AQUA, GRAY = "#257de0", "#f47230", "#00b894", "#a3a3a3"
SERIF = "'Iowan Old Style', 'Palatino Linotype', Palatino, Georgia, serif"

# Map points: three hazard colors + gray "Other" (more hues can't be told apart on a scatter map)
HZ = insights.HAZARD_LABEL
POINT_GROUP = {"Tropical": "Hurricanes", "Flood": "Floods",
               "Severe Storm": "Severe storms & tornadoes", "Tornado": "Severe storms & tornadoes"}
POINT_COLORS = {"Hurricanes": BLUE, "Severe storms & tornadoes": ORANGE, "Floods": AQUA, "Other": GRAY}

st.markdown(f"""
<style>
  h1, h2, h3, h4 {{ font-family: {SERIF} !important; font-weight: 600 !important; letter-spacing: -0.01em; }}
  h1 {{ font-size: 2.1rem !important; }}
  .block-container {{ padding-top: 3.2rem; max-width: 1400px; }}
  .kicker {{ font-size: 0.72rem; letter-spacing: 0.12em; text-transform: uppercase; color: {INK_2}; }}
  .lede {{ color: {INK_2}; font-size: 1.0rem; max-width: 60rem; margin-top: -0.4rem; }}
  .rule {{ border-top: 1px solid {RULE}; margin: 0.6rem 0 1.2rem 0; }}
  .card {{ border-top: 2px solid {INK}; padding: 0.55rem 0.1rem 0.4rem 0.1rem; height: 100%; }}
  .card .num {{ font-family: {SERIF}; font-size: 1.9rem; line-height: 1.1; color: {INK}; margin: 0.25rem 0; }}
  .card .ttl {{ font-size: 0.92rem; color: {INK}; line-height: 1.3; }}
  .card .meta {{ font-size: 0.8rem; color: {INK_2}; margin-top: 0.15rem; }}
  div[data-testid="stMetricValue"] {{ font-family: {SERIF}; }}
  .note {{ font-size: 0.8rem; color: {INK_2}; }}
  button[data-baseweb="tab"] p {{ font-size: 0.95rem; }}
</style>""", unsafe_allow_html=True)

pio.templates["paper"] = go.layout.Template(layout=dict(
    font=dict(family="system-ui, -apple-system, Segoe UI, sans-serif", size=12, color=INK),
    title=dict(font=dict(family=SERIF, size=16)),
    paper_bgcolor=PAPER, plot_bgcolor=PAPER, colorway=[BLUE, ORANGE, AQUA],
    xaxis=dict(gridcolor="#ebe8e1", linecolor=RULE, zeroline=False, ticks=""),
    yaxis=dict(gridcolor="#ebe8e1", linecolor=RULE, zeroline=False, ticks=""),
    legend=dict(title_text="", orientation="h", y=1.08, x=0),
    hoverlabel=dict(bgcolor="white", bordercolor=RULE, font=dict(color=INK)),
    margin=dict(l=10, r=10, t=40, b=10)))
pio.templates.default = "plotly_white+paper"


# ------------------------------------------------------------------ data helpers

@st.cache_resource
def _conn():
    return connect()


def get_conn():
    try:
        return _conn()
    except Exception as e:  # most often: the MySQL server (or the Docker container running it) is not started
        st.error(f"Can't connect to MySQL ({e}). Start your MySQL server (or `docker start cs3200test` if you use "
                 "the Docker setup), check the settings in `.env`, then refresh this page.")
        st.stop()


def to_frame(cur):
    df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    for c in df.columns:  # MySQL DECIMAL comes back as Decimal objects
        if df[c].dtype == object and len(df) and df[c].map(lambda v: hasattr(v, "as_tuple")).any():
            df[c] = df[c].astype(float)
    return df


@st.cache_data(show_spinner=False, ttl=3600)
def q(sql, params=()):
    conn = get_conn()
    conn.ping(reconnect=True)
    cur = conn.cursor()
    cur.execute(sql, params)
    df = to_frame(cur)
    cur.close()
    return df


def money(x):
    if x is None or pd.isna(x):
        return "n/a"
    for div, unit in [(1e9, "B"), (1e6, "M"), (1e3, "K")]:
        if abs(x) >= div:
            return f"${x / div:,.1f}{unit}"
    return f"${x:,.0f}"


def in_list(values):
    return ", ".join(["%s"] * len(values))


def show(fig):
    """Plotly chart with no legend title or toolbar, for a cleaner print-like look."""
    fig.update_layout(legend_title_text="")
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})


@st.cache_data
def counties_geojson():
    return json.load(open(ROOT / "data" / "raw" / "reference" / "geojson-counties-fips.json"))


@st.cache_data
def county_centroids():
    """Rough centroid (mean of the largest polygon's outline) for every county."""
    rows = []
    for f in counties_geojson()["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        ring = max((p[0] for p in polys), key=len)
        lon, lat = np.mean(np.array(ring)[:, :2], axis=0)
        rows.append((f["id"], lat, lon))
    return pd.DataFrame(rows, columns=["county_fips", "lat", "lon"])


@st.cache_data(show_spinner="Loading disasters...", ttl=3600)
def disasters():
    """One row per disaster: payout (2024 $), linked storm damage, population, map location."""
    d = q("""
        SELECT d.disaster_number, d.title, s.state_abbr, s.state_name, d.declaration_type, d.incident_type,
               it.hazard_group, d.incident_begin, d.declaration_date,
               DATEDIFF(d.declaration_date, d.incident_begin) AS days_to_declare, f.factor
        FROM Disaster d
        JOIN State s ON s.state_fips = d.state_fips
        JOIN IncidentType it ON it.incident_type = d.incident_type
        LEFT JOIN v_cpi_factor f ON f.year = YEAR(d.declaration_date) AND f.month = MONTH(d.declaration_date)""")
    pa = q("SELECT disaster_number, SUM(federal_share) AS pa FROM AidProject GROUP BY disaster_number")
    ha = q("SELECT disaster_number, SUM(total_approved_amount) AS ha FROM HouseholdAid GROUP BY disaster_number")
    dmg = q("""
        SELECT l.disaster_number, COUNT(DISTINCT l.event_id) AS storm_reports,
               SUM(sec.damage_share * k.cpi24 / c.cpi_u) AS storm_damage
        FROM EventDisasterLink l
        JOIN StormEventCounty sec ON sec.event_id = l.event_id AND sec.county_fips = l.county_fips
        JOIN StormEvent se ON se.event_id = l.event_id
        JOIN Cpi c ON c.year = YEAR(se.begin_date) AND c.month = MONTH(se.begin_date)
        CROSS JOIN (SELECT AVG(cpi_u) AS cpi24 FROM Cpi WHERE year = 2024) k
        GROUP BY l.disaster_number""")
    pop = q("""
        SELECT dc.disaster_number, COUNT(*) AS counties, SUM(cy.population) AS population
        FROM DisasterCounty dc
        JOIN Disaster d ON d.disaster_number = dc.disaster_number
        LEFT JOIN CountyYear cy ON cy.county_fips = dc.county_fips
             AND cy.year = LEAST(GREATEST(YEAR(d.incident_begin), 1998), 2024)
        GROUP BY dc.disaster_number""")
    for extra in (pa, ha, dmg, pop):
        d = d.merge(extra, on="disaster_number", how="left")
    d["factor"] = d.factor.fillna(1.0)
    d["public_aid"] = d.pa.fillna(0) * d.factor
    d["household_aid"] = d.ha.fillna(0) * d.factor
    d["payout"] = d.public_aid + d.household_aid
    d["counties"] = d.counties.fillna(0).astype(int)
    d["storm_reports"] = d.storm_reports.fillna(0).astype(int)
    d["year"] = pd.to_datetime(d.incident_begin).dt.year

    # Map location: average of the declared counties' centroids (state center if none listed)
    dc = q("SELECT disaster_number, county_fips FROM DisasterCounty").merge(county_centroids(), on="county_fips")
    loc = dc.groupby("disaster_number")[["lat", "lon"]].mean().reset_index()
    cc = county_centroids().assign(state_fips=lambda x: x.county_fips.str[:2])
    st_loc = cc.groupby("state_fips")[["lat", "lon"]].mean().reset_index()
    st_loc = st_loc.merge(q("SELECT state_fips, state_abbr FROM State"), on="state_fips")
    d = d.merge(loc, on="disaster_number", how="left")
    d = d.merge(st_loc[["state_abbr", "lat", "lon"]], on="state_abbr", how="left", suffixes=("", "_st"))
    d["lat"] = d.lat.fillna(d.lat_st)
    d["lon"] = d.lon.fillna(d.lon_st)
    d["map_group"] = d.hazard_group.map(POINT_GROUP).fillna("Other")
    return d.drop(columns=["pa", "ha", "lat_st", "lon_st"])


# ------------------------------------------------------------------ header + filters

st.markdown('<div class="kicker">CS3200 · Final project · NOAA, FEMA, U.S. Census</div>', unsafe_allow_html=True)
st.title("Storm Damage and Disaster Aid in U.S. Counties, 1998–2024")
st.markdown('<div class="lede">How much federal aid did each disaster receive, and how does that compare '
            'with the damage storms caused and the number of people affected? All dollar amounts are adjusted '
            'to 2024 dollars.</div><div class="rule"></div>', unsafe_allow_html=True)

D = disasters()

with st.sidebar:
    st.markdown("### Filters")
    years = st.slider("Incident year", 1998, 2024, (1998, 2024))
    all_groups = sorted(D.hazard_group.dropna().unique())
    default = [g for g in all_groups if g not in ("Non-weather", "Geologic")]
    groups = st.multiselect("Hazard type", all_groups, default=default, format_func=lambda g: HZ.get(g, g))
    states = st.multiselect("State", sorted(D.state_name.unique()), placeholder="All states")
    types = st.multiselect("Declaration type", ["DR", "EM", "FM"], default=["DR"],
                           format_func=lambda t: insights.DECLARATION_LABEL[t],
                           help="Major disaster: the full federal aid package. Emergency: short-term help to save "
                                "lives and property. Fire management grant: help fighting a wildfire.")
    st.markdown("### Proportion")
    measure = st.radio("Compare payout against", ["Linked storm damage", "Population of declared counties"],
                       help="Linked storm damage = NOAA damage from storm reports in the declared counties "
                            "during the incident period.")
    min_damage = st.select_slider(
        "Only count disasters with linked damage of at least", options=[0, 1e5, 1e6, 1e7, 1e8], value=1e6,
        format_func=money, disabled=measure != "Linked storm damage",
        help="Disasters with almost no recorded damage give huge, meaningless ratios.")
    st.markdown('<div class="rule"></div><div class="note">Data: NOAA Storm Events, OpenFEMA (declarations, '
                'Public Assistance, Housing Assistance), Census SAIPE and population estimates, BLS CPI-U.</div>',
                unsafe_allow_html=True)

f = D[D.year.between(*years) & D.hazard_group.isin(groups) & D.declaration_type.isin(types or ["DR", "EM", "FM"])]
if states:
    f = f[f.state_name.isin(states)]
f = f.copy()
if measure == "Linked storm damage":
    ok = f.storm_damage >= max(min_damage, 1)
    f["ratio"] = np.where(ok, f.payout / f.storm_damage, np.nan)
    ratio_label, ratio_fmt = "Aid per $1 of storm damage", (lambda r: f"${r:,.2f}" if r >= 0.1 else f"${r:.2g}")
else:
    f["ratio"] = np.where(f.population > 0, f.payout / f.population, np.nan)
    ratio_label, ratio_fmt = "Aid per resident", (lambda r: f"${r:,.2f}")

tab_dis, tab_ins, tab_query, tab_rq, tab_about = st.tabs(
    ["Disasters", "Insights", "Query the database", "Research questions", "About the data"])


# ------------------------------------------------------------------ tab 1: disasters

def card(col, label, row, value):
    col.markdown(
        f'<div class="card"><div class="kicker">{label}</div><div class="num">{value}</div>'
        f'<div class="ttl">{row.title}</div>'
        f'<div class="meta">{row.state_abbr} · {row.year} · {row.incident_type} · #{row.disaster_number}</div></div>',
        unsafe_allow_html=True)


def render_disasters():
    paid = f[f.payout > 0]
    if paid.empty:
        st.info("No disasters with recorded aid for these filters.")
        return

    k = st.columns(4)
    k[0].metric("Disasters", f"{len(f):,}", f"{len(paid):,} with recorded aid", delta_color="off", delta_arrow="off")
    k[1].metric("Total payout", money(paid.payout.sum()))
    k[2].metric("Median payout", money(paid.payout.median()))
    k[3].metric(f"Median {ratio_label.lower()}", ratio_fmt(paid.ratio.median()) if paid.ratio.notna().any() else "n/a")

    st.markdown("#### Extremes")
    c = st.columns(4)
    card(c[0], "Highest payout", paid.loc[paid.payout.idxmax()], money(paid.payout.max()))
    card(c[1], "Lowest payout", paid.loc[paid.payout.idxmin()], money(paid.payout.min()))
    r = paid[paid.ratio.notna()]
    if len(r):
        card(c[2], f"Highest {ratio_label.lower()}", r.loc[r.ratio.idxmax()], ratio_fmt(r.ratio.max()))
        card(c[3], f"Lowest {ratio_label.lower()}", r.loc[r.ratio.idxmin()], ratio_fmt(r.ratio.min()))
    st.markdown(f'<div class="note" style="margin-top:0.6rem">Lowest payout counts only disasters with some '
                f'recorded aid ({len(f) - len(paid):,} have none in the FEMA aid files). '
                + ("Ratios use disasters with at least " + money(min_damage) + " of linked storm damage."
                   if measure == "Linked storm damage" else "Population is the total for the declared counties "
                                                            "in the incident year.") + '</div>',
                unsafe_allow_html=True)

    st.markdown("#### Where the money went")
    m = paid.copy()
    m["Payout"] = m.payout.map(money)
    m["size"] = np.sqrt(m.payout)
    m["label"] = m.title + " (" + m.state_abbr + " " + m.year.astype(str) + ")"
    fig = px.scatter_map(
        m, lat="lat", lon="lon", size="size", size_max=38, color="map_group",
        color_discrete_map=POINT_COLORS, category_orders={"map_group": list(POINT_COLORS)},
        hover_name="label", hover_data={"Payout": True, "incident_type": True, "size": False, "lat": False,
                                        "lon": False, "map_group": False},
        map_style="carto-positron", zoom=3.1, center={"lat": 38.5, "lon": -96}, height=560, opacity=0.65)
    fig.update_layout(margin=dict(l=0, r=0, t=0, b=0), legend=dict(y=0.98, x=0.01, bgcolor="rgba(255,255,255,0.8)", title_text=""))
    show(fig)
    st.markdown('<div class="note">One point per disaster, placed at the center of its declared counties. '
                'Point area is proportional to payout.</div>', unsafe_allow_html=True)

    st.markdown("#### All disasters")
    a, b, s = st.columns([1.2, 1.2, 2])
    rank_by = a.radio("Rank by", ["Payout", ratio_label], horizontal=True)
    order = b.radio("Order", ["Highest first", "Lowest first"], horizontal=True)
    search = s.text_input("Search title, state or number", placeholder="e.g. Ian, Katrina, TX, 4673")
    t = f.copy()
    if search:
        hit = (t.title.str.contains(search, case=False, regex=False)
               | t.state_abbr.str.fullmatch(search.strip(), case=False)
               | (t.disaster_number.astype(str) == search.strip()))
        t = t[hit]
    key = "payout" if rank_by == "Payout" else "ratio"
    t = t[t[key].notna()].sort_values(key, ascending=order == "Lowest first")
    tbl = t[["disaster_number", "title", "state_abbr", "year", "incident_type", "counties", "days_to_declare"]].copy()
    tbl.insert(4, "kind", t.declaration_type.map(insights.DECLARATION_LABEL))
    tbl["payout_m"] = t.payout / 1e6
    tbl["damage_m"] = t.storm_damage / 1e6
    tbl["ratio"] = t.ratio
    event = st.dataframe(
        tbl, hide_index=True, width="stretch", height=380, on_select="rerun", selection_mode="single-row",
        key="dis_table",
        column_config={
            "disaster_number": st.column_config.NumberColumn("#", format="%d"),
            "title": st.column_config.TextColumn("Title", width="medium"),
            "state_abbr": "State", "year": st.column_config.NumberColumn("Year", format="%d"),
            "incident_type": "Type", "kind": "Declaration", "counties": "Counties",
            "days_to_declare": st.column_config.NumberColumn("Days to declare", format="%d"),
            "payout_m": st.column_config.NumberColumn("Payout ($M)", format="%.1f"),
            "damage_m": st.column_config.NumberColumn("Linked damage ($M)", format="%.1f"),
            "ratio": st.column_config.NumberColumn(ratio_label, format="$%.2f"),
        })
    st.markdown(f'<div class="note">{len(tbl):,} disasters. Click a row to see it in detail below.</div>',
                unsafe_allow_html=True)

    # ---------------- detail for one disaster
    rows = event.selection.rows if event and event.selection else []
    pick = t.iloc[rows[0]] if rows else (t.iloc[0] if len(t) else paid.loc[paid.payout.idxmax()])
    dn = int(pick.disaster_number)
    st.markdown('<div class="rule" style="margin-top:1.6rem"></div>', unsafe_allow_html=True)
    st.markdown(f'<div class="kicker">{insights.DECLARATION_LABEL[pick.declaration_type]} #{dn} · {pick.state_name} · {pick.incident_type}</div>',
                unsafe_allow_html=True)
    st.markdown(f"### {pick.title}")
    k = st.columns(6)
    k[0].metric("Incident began", pd.Timestamp(pick.incident_begin).strftime("%b %Y"))
    k[1].metric("Days to declare", int(pick.days_to_declare))
    k[2].metric("Counties", int(pick.counties))
    k[3].metric("Payout", money(pick.payout))
    k[4].metric("Linked storm damage", money(pick.storm_damage) if pick.storm_reports else "None", f"{pick.storm_reports:,} NOAA reports",
                delta_color="off", delta_arrow="off")
    k[5].metric(ratio_label, ratio_fmt(pick.ratio) if pd.notna(pick.ratio) else "n/a")

    by_county = q("""
        SELECT dc.county_fips, c.county_name,
               COALESCE(pa.amt, 0) + COALESCE(ha.amt, 0) AS aid
        FROM DisasterCounty dc JOIN County c ON c.county_fips = dc.county_fips
        LEFT JOIN (SELECT county_fips, SUM(federal_share) AS amt FROM AidProject
                   WHERE disaster_number = %s GROUP BY county_fips) pa ON pa.county_fips = dc.county_fips
        LEFT JOIN (SELECT county_fips, SUM(total_approved_amount) AS amt FROM HouseholdAid
                   WHERE disaster_number = %s GROUP BY county_fips) ha ON ha.county_fips = dc.county_fips
        WHERE dc.disaster_number = %s""", (dn, dn, dn))
    by_county["aid"] = by_county.aid * pick.factor
    events = q("""
        SELECT se.event_type, se.begin_date, se.begin_lat AS lat, se.begin_lon AS lon,
               COALESCE(se.damage_property, 0) + COALESCE(se.damage_crops, 0) AS damage
        FROM EventDisasterLink l JOIN StormEvent se ON se.event_id = l.event_id
        WHERE l.disaster_number = %s AND se.begin_lat IS NOT NULL
        GROUP BY se.event_id""", (dn,))

    left, right = st.columns([3, 2], gap="large")
    with left:
        fig = go.Figure()
        if len(by_county):
            by_county["Aid"] = by_county.aid.map(money)
            fig.add_trace(go.Choroplethmap(
                geojson=counties_geojson(), locations=by_county.county_fips, z=by_county.aid,
                colorscale=[[0, "#eef5fe"], [0.5, "#6aabf1"], [1, "#0e3d7e"]], marker_opacity=0.75,
                marker_line_width=0.4, marker_line_color="white",
                text=by_county.county_name + "<br>" + by_county.Aid, hoverinfo="text",
                colorbar=dict(title="Aid", thickness=10, len=0.6, tickprefix="$", tickformat=".2s")))
        if len(events):
            fig.add_trace(go.Scattermap(
                lat=events.lat, lon=events.lon, mode="markers", name="NOAA storm reports",
                marker=dict(size=np.clip(np.log10(events.damage + 1) * 2 + 4, 5, 18), color=ORANGE, opacity=0.8),
                text=events.event_type + "<br>" + events.begin_date.astype(str) + "<br>" + events.damage.map(money),
                hoverinfo="text"))
        # frame the declared counties and the storm reports, so nothing is cut off
        pts = by_county[["county_fips"]].merge(county_centroids(), on="county_fips")[["lat", "lon"]]
        pts = pd.concat([pts, events[["lat", "lon"]]]).dropna()
        if len(pts):
            lat, lon = (pts.lat.min() + pts.lat.max()) / 2, (pts.lon.min() + pts.lon.max()) / 2
            span = max(pts.lon.max() - pts.lon.min(), (pts.lat.max() - pts.lat.min()) * 1.8, 0.5)
            zoom = float(np.clip(np.log2(360 / span) - 0.25, 3, 9))
        else:
            lat, lon, zoom = pick.lat, pick.lon, 5.2
        fig.update_layout(map=dict(style="carto-positron", center=dict(lat=lat, lon=lon), zoom=zoom),
                          height=480, margin=dict(l=0, r=0, t=0, b=0), showlegend=False)
        show(fig)
        st.markdown('<div class="note">Blue shading = FEMA aid per declared county. Orange points = NOAA storm '
                    'reports linked to this disaster (same county, during the incident period).</div>',
                    unsafe_allow_html=True)

    with right:
        cats = q("""SELECT dcat.description AS category, SUM(a.federal_share) AS amount
                    FROM AidProject a JOIN DamageCategory dcat ON dcat.category_code = a.category_code
                    WHERE a.disaster_number = %s GROUP BY dcat.description""", (dn,))
        if len(cats):
            cats["amount"] = cats.amount * pick.factor
            cats = cats.sort_values("amount")
            fig = px.bar(cats, x="amount", y="category", orientation="h", text=cats.amount.map(money),
                         title="What public aid paid for", color_discrete_sequence=[BLUE])
            fig.update_traces(textposition="outside", cliponaxis=False, marker_cornerradius=4,
                              hovertemplate="%{y}: %{text}<extra></extra>")
            fig.update_layout(height=300, xaxis=dict(visible=False, range=[0, cats.amount.max() * 1.5]), yaxis_title="",
                              bargap=0.35)
            show(fig)
        ten = q("""SELECT tenure, SUM(valid_registrations) AS applied, SUM(approved_count) AS approved,
                          SUM(total_approved_amount) AS amount
                   FROM HouseholdAid WHERE disaster_number = %s GROUP BY tenure""", (dn,))
        if len(ten):
            ten["rate"] = ten.approved / ten.applied
            ten["txt"] = ten.rate.map("{:.0%}".format) + " of " + ten.applied.map("{:,.0f}".format)
            fig = px.bar(ten, x="rate", y="tenure", orientation="h", text="txt",
                         title="Households approved for aid", color_discrete_sequence=[BLUE])
            fig.update_traces(textposition="outside", cliponaxis=False, marker_cornerradius=4,
                              hovertemplate="%{y}: %{text}<extra></extra>")
            fig.update_layout(height=200, xaxis=dict(visible=False, range=[0, 1.3]), yaxis_title="", bargap=0.4)
            show(fig)
        if not len(cats) and not len(ten):
            st.info("No project-level aid records for this disaster.")


with tab_dis:
    render_disasters()



# ------------------------------------------------------------------ tab: insights (same numbers as scripts/insights.py)

@st.cache_data(show_spinner="Finding patterns (about 20 seconds the first time)...", ttl=3600)
def insight_data():
    return insights.compute(q)


def stat(col, label, value, sub):
    col.markdown(f'<div class="card"><div class="kicker">{label}</div><div class="num">{value}</div>'
                 f'<div class="meta">{sub}</div></div>', unsafe_allow_html=True)


def finding(title, text):
    st.markdown(f"#### {title}")
    st.markdown(f'<div class="lede">{text}</div>', unsafe_allow_html=True)


with tab_ins:
    R = insight_data()
    F = R["facts"]
    hz = R["hazard"].set_index("hazard_group")
    dp = R["days_period"]
    st.markdown('<div class="lede">Patterns across all weather disasters, 1998–2024 (not affected by the sidebar '
                'filters). The same numbers and poster-ready charts are in <code>docs/findings/</code>.</div>',
                unsafe_allow_html=True)
    c = st.columns(4)
    mh = R["main_hazard"].set_index("hazard_group")
    stat(c[0], "Damage with no declaration", money(F["undeclared_damage"]),
         f"{F['pct_damage_undeclared']:.0%} of storm damage hit counties with no declaration that year")
    stat(c[1], "Top 1% of disasters", f"{F['top1_share']:.0%}",
         f"of all aid went to {F['top1_n']} disasters, {F['top1_hurricanes']} of them hurricanes")
    stat(c[2], "Big hail and wind storms", f"{mh.declared_big['Severe Storm']:.0%}",
         "of counties with over $100M of this damage got a declaration")
    stat(c[3], "Days to declare", f"{dp.days.iloc[0]:.0f} → {dp.days.iloc[-1]:.0f}",
         f"median, {dp.period.iloc[0]} vs. {dp.period.iloc[-1]}")
    st.markdown('<div class="rule" style="margin-top:1.2rem"></div>', unsafe_allow_html=True)

    left, right = st.columns(2, gap="large")
    with left:
        finding("1. Hail and wind storms go undeclared; tornado counties get little",
                f"Of counties with over $100M of storm damage in a year, {mh.declared_big['Severe Storm']:.0%} of those hit "
                f"mainly by hail and wind storms got a federal declaration, vs. {mh.declared_big['Tropical']:.0%} for "
                f"hurricanes and {mh.declared_big['Flood']:.0%} for floods. Once declared, tornado-hit counties got "
                f"${mh.aid_per_dollar_declared['Tornado']:.2f} per $1 of damage vs. "
                f"${mh.aid_per_dollar_declared['Tropical']:.2f} for hurricane counties. Private insurance (not in our "
                "data) covers part of the gap.")
        m_ = R["main_hazard"].dropna(subset=["declared_big"]).copy()
        m_["hazard"] = m_.hazard_group.map(HZ)
        fig = px.bar(m_, y="hazard", x="declared_big", orientation="h", color_discrete_sequence=[BLUE],
                     text=m_.declared_big.map("{:.0%}".format), labels={"hazard": "", "declared_big": ""},
                     hover_data={"n_big": True, "hazard": False},
                     category_orders={"hazard": [HZ[h] for h in insights.HAZARDS]})
        fig.update_traces(marker_cornerradius=4, textposition="outside", cliponaxis=False)
        fig.update_layout(height=380, margin_t=60, xaxis=dict(tickformat=".0%", range=[0, 1.15],
                          title="Counties with over $100M of damage that got a declaration"))
        show(fig)
    with right:
        finding("2. A handful of disasters receive most of the money",
                f"The top 1% of major disasters got {F['top1_share']:.0%} of all aid and the top 10% got "
                f"{F['top10_share']:.0%}. In the 50 states, hurricane disasters got {F['hurricane_aid_share_50']:.0%} "
                f"of all aid, while the storms linked to them caused {F['hurricane_damage_share_50']:.0%} of recorded "
                f"damage. The median major disaster received {money(F['median_payout'])}; the average was "
                f"{money(F['mean_payout'])}.")
        cc = R["concentration"]
        fig = go.Figure()
        fig.add_scatter(x=cc.pct_disasters, y=cc.pct_aid, mode="lines", line=dict(color=BLUE, width=2),
                        name="Cumulative share of aid",
                        hovertemplate="Top %{x:.1%} of disasters → %{y:.0%} of aid<extra></extra>")
        fig.add_scatter(x=[0, 1], y=[0, 1], mode="lines", line=dict(color=INK_2, width=1, dash="dash"),
                        name="Equal split", hoverinfo="skip")
        fig.update_layout(height=380, margin_t=60, xaxis=dict(tickformat=".0%", title="Major disasters, largest first"),
                          yaxis=dict(tickformat=".0%", title="Share of all aid"))
        show(fig)

    left, right = st.columns(2, gap="large")
    with left:
        finding("3. Aid grows more slowly than damage",
                f"Across {F['scale_n']:,} major disasters, 10× more damage brings only about "
                f"{10 ** F['scale_slope']:.1f}× more aid, and damage explains only {F['scale_r2']:.0%} of the "
                "variation (log scale). Points far above the line mostly have under-recorded NOAA damage.")
        sc = R["scale"].copy()
        sc["group"] = sc.hazard_group.map(POINT_GROUP).fillna("Other")
        sc["label"] = sc.title + " (" + sc.state_abbr + " " + sc.yr.astype(str) + ")"
        sc["Damage"], sc["Aid"] = sc.damage.map(money), sc.aid.map(money)
        fig = px.scatter(sc, x="damage", y="aid", color="group", log_x=True, log_y=True, opacity=0.6,
                         color_discrete_map=POINT_COLORS, category_orders={"group": list(POINT_COLORS)},
                         hover_name="label", hover_data={"Damage": True, "Aid": True, "damage": False, "aid": False,
                                                         "group": False},
                         labels={"damage": "Linked storm damage", "aid": "FEMA aid"})
        xs = np.logspace(6, np.log10(sc.damage.max()), 40)
        k = sc.predicted.iloc[0] / sc.damage.iloc[0] ** F["scale_slope"]
        fig.add_scatter(x=xs, y=k * xs ** F["scale_slope"], mode="lines", line=dict(color=INK, width=2),
                        name=f"Fit (slope {F['scale_slope']:.2f})", hoverinfo="skip")
        fig.add_scatter(x=xs, y=xs, mode="lines", line=dict(color=INK_2, width=1, dash="dash"),
                        name="$1 aid per $1 damage", hoverinfo="skip")
        fig.update_traces(marker_size=7, selector=dict(mode="markers"))
        fig.update_layout(height=420, margin_t=70, xaxis_tickprefix="$", yaxis_tickprefix="$",
                          xaxis_tickformat=".0s", yaxis_tickformat=".0s")
        show(fig)
    with right:
        dh = R["days_hazard"].set_index("hazard_group").days
        finding("4. Declarations are getting slower",
                f"The median time from the start of a disaster to a major declaration rose from {dp.days.iloc[0]:.0f} "
                f"days to {dp.days.iloc[-1]:.0f} days. Hurricanes are declared fastest ({dh['Tropical']:.0f} days), "
                f"floods slowest ({dh['Flood']:.0f} days).")
        fig = px.bar(dp, x=dp.period.astype(str), y="days", text=dp.days.map("{:.0f}".format),
                     labels={"x": "", "period": "", "days": "Median days to declare"}, color_discrete_sequence=[BLUE])
        fig.update_traces(marker_cornerradius=4, textposition="outside", cliponaxis=False,
                          hovertemplate="%{x}: %{y:.0f} days<extra></extra>")
        fig.update_layout(height=420, margin_t=70, bargap=0.4)
        show(fig)

    left, right = st.columns(2, gap="large")
    with left:
        di = R["declared_by_income"]
        ar = R["aid_ratio_by_area"].set_index("area").aid_per_dollar
        top = di[di.bin == insights.BIN_LABELS[-1]].set_index("income").declared
        finding("5. Same damage, different outcome",
                f"Counties with over $100M of storm damage in a year were declared {top.iloc[0]:.0%} of the time in "
                f"the lowest-income fifth vs. {top.iloc[-1]:.0%} in the highest. Rural counties are declared more "
                f"often too, but once declared get ${ar['Rural']:.2f} per $1 of damage vs. ${ar['Metro']:.2f} for "
                "metro counties. Lower-income counties cluster in the hurricane belt, which explains part of this.")
        fig = px.bar(di, x="bin", y="declared", color="income", barmode="group",
                     color_discrete_sequence=["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"],
                     labels={"bin": "County storm damage in a year", "declared": "Share declared", "income": ""},
                     category_orders={"income": insights.INCOME_LABELS, "bin": insights.BIN_LABELS})
        fig.update_traces(marker_cornerradius=3, hovertemplate="%{x}: %{y:.0%} declared<extra></extra>")
        fig.update_layout(height=400, margin_t=70, yaxis=dict(tickformat=".0%", range=[0, 1]))
        show(fig)
    with right:
        st_ = R["state"]
        rg = R["region"].set_index("fema_region").aid_per_dollar
        finding("6. Where storm damage goes undeclared",
                f"Aid per $1 of damage ranges from ${rg.max():.2f} in FEMA Region {rg.idxmax()} (NY, NJ, PR, VI) "
                f"to ${rg.min():.2f} in Region {rg.idxmin()} (Mountain West). The map shows the share of each state's "
                "storm damage that happened in counties with no declaration that year: mostly hail and tornado states.")
        fig = px.choropleth(st_, locations="state_abbr", locationmode="USA-states", color="undeclared_share",
                            scope="usa", range_color=(0, 1),
                            color_continuous_scale=[[0, "#eef5fe"], [0.5, "#6aabf1"], [1, "#0e3d7e"]],
                            hover_data={"undeclared_share": ":.0%", "damage": ":$,.0f", "state_abbr": False},
                            labels={"undeclared_share": "Undeclared", "damage": "Storm damage"})
        fig.update_layout(height=400, margin=dict(l=0, r=0, t=10, b=0), geo_bgcolor=PAPER,
                          coloraxis_colorbar=dict(thickness=10, tickformat=".0%", title=""))
        show(fig)

    t = R["tenure"].set_index("tenure")
    finding("7. Renters vs. homeowners",
            f"Renters were approved for household aid {t.rate['Renter']:.1%} of the time vs. {t.rate['Owner']:.1%} "
            f"for owners (lower in {F['renter_lower_years']} of {F['tenure_years']} years), and approved renters "
            f"received {money(t.per_household['Renter'])} on average vs. {money(t.per_household['Owner'])}.")

    st.markdown("#### The most underfunded big disasters")
    bh = R["big_by_hazard"]
    st.markdown(f'<div class="note">Least aid per $1 of linked storm damage among the {F["n_big_disasters"]} major '
                'disasters since 1999 with over $1B of damage. Median aid per $1 by type: '
                + ", ".join(f"{HZ[x.hazard_group]} {x.median * 100:.0f}¢ (n={x.n:.0f})" for x in bh.itertuples())
                + '.</div>', unsafe_allow_html=True)
    ub = R["underfunded_big"].copy()
    ub["hazard_group"] = ub.hazard_group.map(HZ)
    ub["damage"], ub["aid"] = ub.damage.map(money), ub.aid.map(money)
    ub["aid_per_dollar"] = ub.aid_per_dollar.map(lambda v: f"{v * 100:.1f}¢")
    ub.columns = ["Disaster", "State", "Year", "Type", "Storm damage", "Aid", "Aid per $1"]
    st.dataframe(ub, hide_index=True, width="stretch")

    st.markdown("#### Largest losses with no declaration")
    u = R["undeclared_top"].copy()
    u["damage"] = u.damage.map(money)
    u.columns = ["County", "State", "Year", "Storm damage"]
    st.dataframe(u, hide_index=True, width="stretch")
    st.markdown('<div class="note">Mostly hailstorms over large metro areas, where losses are covered by private '
                'insurance. Caveats: NOAA damage values are estimates; aid excludes flood insurance, SBA loans and '
                'mitigation grants; all patterns are descriptive, not causal.</div>', unsafe_allow_html=True)


# ------------------------------------------------------------------ tab 2: SQL query console

def preset_queries():
    """Pull the commented queries out of sql/analysis.sql so the presets match the report."""
    text = (ROOT / "sql" / "analysis.sql").read_text(encoding="utf-8")
    out = {}
    for block in text.split(";"):
        lines = [ln for ln in block.strip().splitlines()]
        names = [ln.strip("- ").strip() for ln in lines if ln.startswith("-- ") and not ln.startswith("-- Research")
                 and not ln.startswith("-- or run")]
        sql = "\n".join(ln for ln in lines if not ln.startswith("--")).strip()
        if sql.upper().startswith(("SELECT", "WITH")) and names:
            out[names[-1]] = sql
    return out


PRESETS = {
    "Largest weather disasters by payout": """SELECT disaster_number AS `Disaster #`, title AS `Disaster`, state_abbr AS `State`,
       incident_begin AS `Began`, days_to_declare AS `Days to declare`,
       ROUND((public_aid_2024 + household_aid_2024) / 1e6, 1) AS `Aid ($ millions, 2024)`
FROM v_disaster_summary
WHERE hazard_group NOT IN ('Non-weather', 'Geologic')   -- leave out COVID, attacks, earthquakes
ORDER BY public_aid_2024 + household_aid_2024 DESC
LIMIT 25""",
    **preset_queries(),
    "Storm reports linked to one disaster (Hurricane Ian = 4673)": """SELECT se.event_type, se.begin_date, c.county_name,
       sec.damage_share AS damage
FROM EventDisasterLink l
JOIN StormEvent se        ON se.event_id = l.event_id
JOIN StormEventCounty sec ON sec.event_id = l.event_id AND sec.county_fips = l.county_fips
JOIN County c             ON c.county_fips = l.county_fips
WHERE l.disaster_number = 4673
ORDER BY damage DESC
LIMIT 100""",
    "Blank": "SELECT * FROM Disaster LIMIT 20",
}

READ_ONLY = re.compile(r"^\s*(SELECT|WITH|SHOW|DESCRIBE|DESC|EXPLAIN)\b", re.I)


def run_readonly(sql):
    conn = connect()  # separate connection so a slow query never blocks the app's own queries
    try:
        cur = conn.cursor()
        cur.execute("SET SESSION TRANSACTION READ ONLY")
        cur.execute("SET SESSION max_execution_time = 60000")
        t0 = time.time()
        cur.execute(sql)
        df = to_frame(cur) if cur.description else pd.DataFrame()
        return df, time.time() - t0
    finally:
        conn.close()


with tab_query:
    st.markdown("#### Query the database")
    st.markdown('<div class="lede">Write any read-only SQL against <code>disaster_aid</code>, or start from one of '
                'the research-question queries in <code>sql/analysis.sql</code>. Queries stop after 60 seconds.'
                '</div>', unsafe_allow_html=True)
    left, right = st.columns([3, 1], gap="large")
    with left:
        name = st.selectbox("Start from", list(PRESETS))
        sql = st.text_area("SQL", PRESETS[name], height=260, key=f"sql_{name}")
        go_btn = st.button("Run query", type="primary")
        if go_btn:
            statements = [s for s in sql.strip().rstrip(";").split(";") if s.strip()]
            if len(statements) != 1 or not READ_ONLY.match(statements[0]):
                st.error("Only a single read-only statement (SELECT, WITH, SHOW, DESCRIBE, EXPLAIN) is allowed.")
            else:
                try:
                    with st.spinner("Running..."):
                        res, secs = run_readonly(statements[0])
                    st.markdown(f'<div class="note">{len(res):,} rows · {secs:.2f} s'
                                + (" · showing the first 5,000" if len(res) > 5000 else "") + '</div>',
                                unsafe_allow_html=True)
                    st.dataframe(res.head(5000), hide_index=True, width="stretch")
                    st.download_button("Download CSV", res.to_csv(index=False), "query_result.csv", "text/csv")
                except Exception as e:  # show MySQL's message instead of a stack trace
                    st.error(str(e))
    with right:
        st.markdown("**Tables**")
        cols = q("""SELECT table_name, column_name, column_type FROM information_schema.columns
                    WHERE table_schema = DATABASE() ORDER BY table_name, ordinal_position""")
        cols.columns = ["table", "column", "type"]
        for tname, g in cols.groupby("table", sort=True):
            with st.expander(tname):
                st.dataframe(g[["column", "type"]], hide_index=True, width="stretch")


# ------------------------------------------------------------------ tab 3: research questions

with tab_rq:
    gf = f"year BETWEEN %s AND %s AND hazard_group IN ({in_list(groups)})"
    gp = (years[0], years[1], *groups)
    st.markdown('<div class="note">These charts follow the year and hazard filters in the sidebar.</div>',
                unsafe_allow_html=True)

    st.markdown("#### 1. Which disaster types cause the most damage, and which receive the most aid?")
    q1 = q(f"""SELECT hazard_group, SUM(storm_damage) AS damage, SUM(public_aid + household_aid) AS aid
               FROM CountyHazardYear WHERE {gf} GROUP BY hazard_group""", gp)
    q1m = q1.melt("hazard_group", ["damage", "aid"], "measure", "dollars")
    q1m["measure"] = q1m.measure.map({"damage": "Storm damage (NOAA)", "aid": "FEMA aid"})
    q1m["hazard_group"] = q1m.hazard_group.map(lambda g: HZ.get(g, g))
    fig = px.bar(q1m, y="hazard_group", x="dollars", color="measure", barmode="group", orientation="h",
                 labels={"hazard_group": "", "dollars": "2024 dollars"})
    fig.update_traces(marker_cornerradius=4)
    fig.update_layout(height=400, margin_t=60, yaxis={"categoryorder": "total ascending"}, xaxis_tickprefix="$",
                      xaxis_tickformat=".2s")
    show(fig)

    st.markdown("#### 2. How much aid is given per dollar of damage, by state?")
    q2 = q(f"""SELECT s.state_abbr, SUM(t.storm_damage) AS damage, SUM(t.public_aid + t.household_aid) AS aid
               FROM CountyHazardYear t JOIN County c ON c.county_fips = t.county_fips
               JOIN State s ON s.state_fips = c.state_fips
               WHERE t.year BETWEEN %s AND %s AND t.hazard_group IN ({in_list(groups)})
               GROUP BY s.state_abbr HAVING damage > 0""", gp)
    q2["aid_per_dollar"] = q2.aid / q2.damage
    fig = px.choropleth(q2, locations="state_abbr", locationmode="USA-states", color="aid_per_dollar", scope="usa",
                        color_continuous_scale=[[0, "#eef5fe"], [0.5, "#6aabf1"], [1, "#0e3d7e"]],
                        range_color=(0, q2.aid_per_dollar.quantile(0.9)), labels={"aid_per_dollar": "Aid per $1"},
                        hover_data={"damage": ":$,.0f", "aid": ":$,.0f"})
    fig.update_layout(height=420, margin=dict(l=0, r=0, t=0, b=0), geo_bgcolor=PAPER,
                      coloraxis_colorbar=dict(thickness=10, tickprefix="$"))
    show(fig)

    st.markdown("#### 3. How long does it take for a disaster to be declared?")
    q3 = f[(f.declaration_type == "DR") & (f.days_to_declare >= 0)].groupby("year").days_to_declare.median()
    fig = px.line(q3.reset_index(), x="year", y="days_to_declare", markers=True,
                  labels={"days_to_declare": "Median days to declare", "year": ""})
    fig.update_traces(line_width=2, marker_size=8)
    fig.update_layout(height=320)
    show(fig)

    st.markdown("#### 4. Do lower-income or rural counties get less aid for similar damage?")
    q4 = q(f"""SELECT t.county_fips, c.is_rural, SUM(t.storm_damage) AS damage,
                      SUM(t.public_aid + t.household_aid) AS aid, AVG(cy.median_household_inc) AS income
               FROM CountyHazardYear t JOIN County c ON c.county_fips = t.county_fips
               LEFT JOIN CountyYear cy ON cy.county_fips = t.county_fips AND cy.year = t.year
               WHERE t.year BETWEEN %s AND %s AND t.hazard_group IN ({in_list(groups)})
               GROUP BY t.county_fips, c.is_rural HAVING damage > 0""", gp)
    q4 = q4[q4.income.notna()]
    q4["Income group"] = pd.qcut(q4.income, 5, labels=["Lowest 20%", "Low", "Middle", "High", "Highest 20%"])
    q4["Area"] = np.where(q4.is_rural == 1, "Rural", "Metro")
    g4 = q4.groupby(["Income group", "Area"], observed=True)[["aid", "damage"]].sum().reset_index()
    g4["Aid per $1 of damage"] = g4.aid / g4.damage
    fig = px.bar(g4, x="Income group", y="Aid per $1 of damage", color="Area", barmode="group",
                 text=g4["Aid per $1 of damage"].map("${:.2f}".format), labels={"Income group": ""})
    fig.update_traces(marker_cornerradius=4, textposition="outside", cliponaxis=False)
    fig.update_layout(height=380, margin_t=60, yaxis_tickprefix="$", yaxis_range=[0, g4["Aid per $1 of damage"].max() * 1.2])
    show(fig)
    st.markdown('<div class="note">Counties grouped into fifths by median household income. Descriptive only: '
                'aid also depends on insurance, damage to public buildings and how complete NOAA damage '
                'estimates are.</div>', unsafe_allow_html=True)

    st.markdown("#### 5. Are renters and homeowners approved for household aid at the same rate?")
    q5 = q(f"""SELECT year, tenure, SUM(valid_registrations) AS applied, SUM(approved_count) AS approved
               FROM v_household_aid WHERE {gf} GROUP BY year, tenure""", gp)
    q5["Approval rate"] = q5.approved / q5.applied
    fig = px.line(q5.sort_values("year"), x="year", y="Approval rate", color="tenure", markers=True,
                  labels={"year": ""})
    fig.update_traces(line_width=2, marker_size=8)
    fig.update_layout(height=340, margin_t=60, yaxis_tickformat=".0%")
    show(fig)


# ------------------------------------------------------------------ tab 4: about

with tab_about:
    counts = q("""SELECT table_name AS `Table`, table_rows AS `Rows (approx.)`
                  FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'
                  ORDER BY table_rows DESC""")
    left, right = st.columns([3, 2], gap="large")
    left.markdown("""
#### Key terms
- **Major disaster declaration**: the President's declaration that unlocks the full federal aid package.
  Most of the analysis uses these.
- **Emergency declaration**: smaller, short-term federal help to protect lives and property (e.g. before a hurricane).
- **Fire management grant**: federal help paying for fighting a large wildfire.
- **Public Assistance**: FEMA money to local governments to clear debris and rebuild roads, utilities and public buildings.
- **Housing Assistance**: FEMA money to individual homeowners and renters for repairs and temporary housing.
- **FEMA region**: FEMA splits the country into 10 regions, each with its own office.

#### How the numbers are built
- **Payout** = FEMA Public Assistance (federal share of every funded project) + Individuals and
  Households Program housing aid approved for owners and renters. Converted to 2024 dollars with the
  CPI-U for the declaration month.
- **Linked storm damage** = NOAA property and crop damage from storm reports in a declared county
  whose start date falls inside the disaster's incident period (weather disasters only). Reports
  recorded by weather zone are split evenly across the zone's counties.
- **Population** = Census population of the declared counties in the incident year.
- Disasters without county-level declarations (statewide) are placed at the center of the state on the map.

#### Caveats
- NOAA damage values are estimates and about a third of storm reports have none, so ratios run high
  where damage was under-recorded.
- Housing aid is reported by ZIP code and matched to counties by name (95% matched).
- Aid amounts reflect what had been obligated when the FEMA files were downloaded; recent disasters may
  still be growing.
""")
    right.markdown("#### Tables in the database")
    right.dataframe(counts, hide_index=True, width="stretch")
