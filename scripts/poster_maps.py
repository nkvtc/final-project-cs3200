"""Full-page landscape maps for the poster (letter size, 300 dpi):

    python scripts/poster_maps.py   # -> docs/poster/img/map_us.png, map_katrina.png

Needs the database running, internet (map tiles), Microsoft Edge or Chrome, and playwright.
"""
import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from playwright.sync_api import sync_playwright

from db import ROOT, connect
from insights import WEATHER

OUT = ROOT / "docs" / "poster" / "img"
W, H = 1650, 1275            # CSS pixels for an 11 x 8.5 in page (150 px per inch); screenshot at 2x = 300 dpi
FONT = dict(family="Arial", size=36, color="#111")
COLORS = {"Hurricanes": "#257de0", "Severe storms & tornadoes": "#f47230", "Floods": "#00b894", "Other": "#9a9a9a"}
GROUP = {"Tropical": "Hurricanes", "Flood": "Floods", "Severe Storm": "Severe storms & tornadoes",
         "Tornado": "Severe storms & tornadoes"}
KATRINA = 1603

conn = connect()


def q(sql):
    cur = conn.cursor()
    cur.execute(sql)
    df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
    for c in df.columns:
        if df[c].dtype == object and len(df) and df[c].map(lambda v: hasattr(v, "as_tuple")).any():
            df[c] = df[c].astype(float)
    return df


def centroids():
    geo = json.load(open(ROOT / "data" / "raw" / "reference" / "geojson-counties-fips.json"))
    rows = []
    for f in geo["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        ring = max((p[0] for p in polys), key=len)
        lon, lat = np.mean(np.array(ring)[:, :2], axis=0)
        rows.append((f["id"], lat, lon))
    return geo, pd.DataFrame(rows, columns=["county_fips", "lat", "lon"])


def us_map(cc):
    d = q(f"""SELECT d.disaster_number, it.hazard_group,
                     COALESCE(pa.amt, 0) + COALESCE(ha.amt, 0) AS aid
              FROM Disaster d JOIN IncidentType it ON it.incident_type = d.incident_type
              LEFT JOIN (SELECT disaster_number, SUM(federal_share_2024) amt FROM v_public_aid GROUP BY 1) pa
                     ON pa.disaster_number = d.disaster_number
              LEFT JOIN (SELECT disaster_number, SUM(approved_2024) amt FROM v_household_aid GROUP BY 1) ha
                     ON ha.disaster_number = d.disaster_number
              WHERE it.{WEATHER} AND d.declaration_type = 'DR' AND YEAR(d.incident_begin) BETWEEN 1998 AND 2024""")
    loc = (q("SELECT disaster_number, county_fips FROM DisasterCounty").merge(cc, on="county_fips")
           .groupby("disaster_number")[["lat", "lon"]].mean().reset_index())
    d = d[d.aid > 0].merge(loc, on="disaster_number").sort_values("aid", ascending=False)
    d["group"] = d.hazard_group.map(GROUP).fillna("Other")
    fig = go.Figure()
    for g, color in COLORS.items():
        x = d[d.group == g]
        fig.add_trace(go.Scattermap(lat=x.lat, lon=x.lon, mode="markers", name=g,
                                    marker=dict(size=np.sqrt(x.aid) / np.sqrt(d.aid.max()) * 95 + 5,
                                                color=color, opacity=0.6)))
    # size key
    size = lambda v: np.sqrt(v) / np.sqrt(d.aid.max()) * 95 + 5
    fig.add_trace(go.Scattermap(lat=[27.3], lon=[-123.6], mode="text", showlegend=False, text=["<b>Aid</b>"],
                                textposition="middle right", textfont=dict(size=30, color="#111")))
    for v, lat in [(1e9, 25.6), (1e10, 23.6), (4e10, 20.4)]:
        fig.add_trace(go.Scattermap(lat=[lat], lon=[-122.2], mode="markers+text", showlegend=False,
                                    marker=dict(size=size(v), color="#bbb", opacity=0.7),
                                    text=[f"        ${v / 1e9:g}B"], textposition="middle right",
                                    textfont=dict(size=28, color="#111")))
    fig.update_layout(map=dict(style="carto-positron", center=dict(lat=35.6, lon=-94.6), zoom=4.15),
                      legend=dict(x=0.012, y=0.985, bgcolor="rgba(255,255,255,0.9)", font=FONT, itemsizing="constant",
                                  title=dict(text="<b>Aid to each major disaster, 1998–2024</b>", font=FONT)))
    return fig


def katrina_map(geo, cc):
    aid = q(f"""SELECT dc.county_fips, COALESCE(pa.amt, 0) + COALESCE(ha.amt, 0) AS aid
                FROM DisasterCounty dc
                LEFT JOIN (SELECT county_fips, SUM(federal_share_2024) amt FROM v_public_aid
                           WHERE disaster_number = {KATRINA} GROUP BY 1) pa ON pa.county_fips = dc.county_fips
                LEFT JOIN (SELECT county_fips, SUM(approved_2024) amt FROM v_household_aid
                           WHERE disaster_number = {KATRINA} GROUP BY 1) ha ON ha.county_fips = dc.county_fips
                WHERE dc.disaster_number = {KATRINA}""")
    ev = q(f"""SELECT se.begin_lat AS lat, se.begin_lon AS lon
               FROM EventDisasterLink l JOIN StormEvent se ON se.event_id = l.event_id
               WHERE l.disaster_number = {KATRINA} AND se.begin_lat IS NOT NULL GROUP BY se.event_id""")
    fig = go.Figure(go.Choroplethmap(
        geojson=geo, locations=aid.county_fips, z=aid.aid / 1e9, zmin=0, marker_opacity=0.8,
        colorscale=[[0, "#eef5fe"], [0.15, "#9cc6f5"], [0.5, "#2f7fd8"], [1, "#0b2f66"]],
        marker_line_width=0.8, marker_line_color="white",
        colorbar=dict(title=dict(text="<b>FEMA aid</b><br>(billions)", font=FONT), tickfont=FONT, tickprefix="$",
                      ticksuffix="B", thickness=28, len=0.55, x=0.985, xanchor="right", y=0.5,
                      bgcolor="rgba(255,255,255,0.9)")))
    fig.add_trace(go.Scattermap(lat=ev.lat, lon=ev.lon, mode="markers", name="NOAA storm reports linked to Katrina",
                                marker=dict(size=22, color="#f47230", opacity=0.85)))
    fig.add_trace(go.Scattermap(lat=[None], lon=[None], mode="markers", name="Parish shading = FEMA aid",
                                marker=dict(size=22, color="#2f7fd8")))
    pts = pd.concat([aid[["county_fips"]].merge(cc, on="county_fips")[["lat", "lon"]], ev])
    lat, lon = (pts.lat.min() + pts.lat.max()) / 2, (pts.lon.min() + pts.lon.max()) / 2
    fig.update_layout(map=dict(style="carto-positron", center=dict(lat=lat + 0.25, lon=lon + 0.45), zoom=6.75),
                      legend=dict(x=0.012, y=0.985, bgcolor="rgba(255,255,255,0.9)", font=FONT,
                                  title=dict(text="<b>Hurricane Katrina, Louisiana, 2005</b>", font=FONT)))
    return fig


def render(figs):
    with sync_playwright() as p:
        try:
            b = p.chromium.launch(channel="msedge")
        except Exception:
            b = p.chromium.launch(channel="chrome")
        page = b.new_page(viewport={"width": W, "height": H}, device_scale_factor=2)
        with tempfile.TemporaryDirectory() as tmp:
            for name, fig in figs.items():
                fig.update_layout(width=W, height=H, margin=dict(l=0, r=0, t=0, b=0), font=FONT)
                html = Path(tmp) / f"{name}.html"
                fig.write_html(html, include_plotlyjs=True, config={"staticPlot": True})
                page.goto(html.as_uri())
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(4000)
                page.screenshot(path=str(OUT / f"{name}.png"))
                print("wrote", OUT / f"{name}.png")
        b.close()


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    geo, cc = centroids()
    render({"map_us": us_map(cc), "map_katrina": katrina_map(geo, cc)})
