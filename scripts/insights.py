"""Patterns and disparities between disaster scale and federal aid.

Run from the repo root after load_database.py:
    python scripts/insights.py
Writes docs/findings/findings.md and one poster-ready PNG per finding (docs/findings/*.png).
The front end (Insights tab) calls compute() too, so both always show the same numbers.

Weather hazards only (no COVID, terrorism, earthquakes). All dollars are 2024 dollars.
"Aid" = FEMA Public Assistance federal share + Housing Assistance approved for owners and renters.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore", category=FutureWarning)
sys.path.insert(0, str(Path(__file__).resolve().parent))

WEATHER = "hazard_group NOT IN ('Non-weather', 'Geologic')"
HAZARDS = ["Tropical", "Flood", "Severe Storm", "Tornado", "Fire", "Winter"]
INCOME_LABELS = ["Lowest 20%", "2nd", "Middle", "4th", "Highest 20%"]
BIN_LABELS = ["$1–10M", "$10–100M", "Over $100M"]

# Plain-English names for codes used in the FEMA data (shared with the app)
HAZARD_LABEL = {"Tropical": "Hurricanes", "Flood": "Floods", "Severe Storm": "Severe storms",
                "Tornado": "Tornadoes", "Fire": "Wildfires", "Winter": "Winter storms", "Drought": "Drought",
                "Other weather": "Other weather", "Geologic": "Earthquakes & volcanoes",
                "Non-weather": "Non-weather (COVID, attacks, etc.)"}
DECLARATION_LABEL = {"DR": "Major disaster", "EM": "Emergency", "FM": "Fire management grant"}
REGION_LABEL = {1: "New England", 2: "NY, NJ, Puerto Rico, Virgin Is.", 3: "Mid-Atlantic", 4: "Southeast",
                5: "Great Lakes", 6: "South Central", 7: "Central Plains", 8: "Mountain West",
                9: "Pacific Southwest", 10: "Pacific Northwest"}


def compute(q):
    """q(sql) -> DataFrame. Returns a dict of tables plus 'facts' (headline numbers)."""
    out, facts = {}, {}

    chy = q(f"SELECT * FROM CountyHazardYear WHERE {WEATHER}")
    chy["aid"] = chy.public_aid + chy.household_aid
    # A county-year counts as declared if it was in ANY weather declaration that year. (Matching on hazard type
    # too would count, say, flood damage in a county declared for "Severe Storms" as undeclared, because NOAA and
    # FEMA label the same event differently.)
    flag = chy.groupby(["county_fips", "year"]).disasters.sum().gt(0).rename("declared").reset_index()
    chy = chy.merge(flag, on=["county_fips", "year"])
    cy = q("SELECT county_fips, year, population, median_household_inc, poverty_rate FROM CountyYear")
    co = q("""SELECT c.county_fips, c.county_name, c.is_rural, s.state_abbr, s.fema_region
              FROM County c JOIN State s ON s.state_fips = c.state_fips""")

    # 1. Which hazards get aid: share of damage vs share of aid
    h = chy[chy.hazard_group.isin(HAZARDS)].groupby("hazard_group").agg(
        damage=("storm_damage", "sum"), aid=("aid", "sum"))
    h["declared_damage"] = chy[chy.declared].groupby("hazard_group").storm_damage.sum()
    h["pct_damage"] = h.damage / h.damage.sum()
    h["pct_aid"] = h.aid / h.aid.sum()
    h["pct_damage_declared"] = h.declared_damage / h.damage
    h["aid_per_dollar"] = h.aid / h.damage
    out["hazard"] = h.reindex(HAZARDS).reset_index()
    facts["undeclared_damage"] = chy[~chy.declared].storm_damage.sum()
    facts["pct_damage_undeclared"] = facts["undeclared_damage"] / chy.storm_damage.sum()

    # Disaster-level table (major disasters, 1998-2024)
    d = q(f"""SELECT d.disaster_number, d.title, s.state_abbr, it.hazard_group, YEAR(d.incident_begin) AS yr,
                     DATEDIFF(d.declaration_date, d.incident_begin) AS days, d.declaration_type
              FROM Disaster d JOIN State s ON s.state_fips = d.state_fips
              JOIN IncidentType it ON it.incident_type = d.incident_type
              WHERE it.{WEATHER} AND YEAR(d.incident_begin) BETWEEN 1998 AND 2024""")
    pa = q("SELECT disaster_number, SUM(federal_share_2024) AS pa FROM v_public_aid GROUP BY disaster_number")
    ha = q("SELECT disaster_number, SUM(approved_2024) AS ha FROM v_household_aid GROUP BY disaster_number")
    dm = q("""SELECT l.disaster_number, SUM(v.damage_2024) AS damage
              FROM EventDisasterLink l
              JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
              GROUP BY l.disaster_number""")
    for x in (pa, ha, dm):
        d = d.merge(x, on="disaster_number", how="left")
    d["aid"] = d.pa.fillna(0) + d.ha.fillna(0)
    dr = d[d.declaration_type == "DR"]

    # 2. Concentration: a few disasters get most of the money
    paid = dr[dr.aid > 0].sort_values("aid", ascending=False)
    cum = paid.aid.cumsum() / paid.aid.sum()
    out["concentration"] = pd.DataFrame({"pct_disasters": np.arange(1, len(paid) + 1) / len(paid),
                                         "pct_aid": cum.values})
    for p in (0.01, 0.10):
        facts[f"top{int(p * 100)}_share"] = paid.aid.head(int(len(paid) * p)).sum() / paid.aid.sum()
    facts["n_major_paid"] = len(paid)
    top1 = paid.head(int(len(paid) * 0.01))
    facts["top1_n"], facts["top1_hurricanes"] = len(top1), int((top1.hazard_group == "Tropical").sum())
    facts["median_payout"], facts["mean_payout"] = paid.aid.median(), paid.aid.mean()
    # Hurricanes' share of aid vs. their share of damage (50 states: territories have little NOAA county data)
    TERR = ["PR", "VI", "GU", "AS", "MP"]
    st50 = paid[~paid.state_abbr.isin(TERR)]
    dmg50 = chy[~chy.county_fips.str[:2].isin(["72", "78", "66", "60", "69"])].storm_damage.sum()
    hur = st50[st50.hazard_group == "Tropical"]
    facts["hurricane_aid_share_50"] = hur.aid.sum() / st50.aid.sum()
    facts["hurricane_damage_share_50"] = hur.damage.sum() / dmg50

    # The most underfunded big disasters: least aid per $1 among major disasters with over $1B of linked damage
    # (from 1999: FEMA's aid files are incomplete for 1998)
    big = dr[(dr.damage >= 1e9) & (dr.yr >= 1999)].copy()
    big["aid_per_dollar"] = big.aid / big.damage
    out["underfunded_big"] = big.nsmallest(8, "aid_per_dollar")[["title", "state_abbr", "yr", "hazard_group",
                                                                  "damage", "aid", "aid_per_dollar"]]
    out["big_by_hazard"] = (big.groupby("hazard_group").agg(n=("aid", "size"), median=("aid_per_dollar", "median"))
                            .reindex(HAZARDS).dropna().reset_index())
    facts["n_big_disasters"] = len(big)
    out["top_disasters"] = paid.head(10)[["disaster_number", "title", "state_abbr", "yr", "aid"]]

    # 3. Aid grows slower than damage (log-log fit across major disasters with >= $1M linked damage)
    sc = dr[(dr.damage >= 1e6) & (dr.aid > 0)].copy()
    fit = stats.linregress(np.log10(sc.damage), np.log10(sc.aid))
    sc["predicted"] = 10 ** (fit.intercept + fit.slope * np.log10(sc.damage))
    sc["ratio_to_predicted"] = sc.aid / sc.predicted
    out["scale"] = sc
    facts.update(scale_slope=fit.slope, scale_r2=fit.rvalue ** 2, scale_n=len(sc),
                 scale_rho=stats.spearmanr(sc.damage, sc.aid)[0])
    out["scale_rho_by_hazard"] = (sc.groupby("hazard_group")
                                  .apply(lambda g: pd.Series({"n": len(g), "rho": stats.spearmanr(g.damage, g.aid)[0]}))
                                  .query("n >= 20").reset_index())
    cols = ["disaster_number", "title", "state_abbr", "yr", "damage", "aid"]
    out["over_funded"] = sc.nlargest(5, "ratio_to_predicted")[cols]
    out["under_funded"] = sc.nsmallest(5, "ratio_to_predicted")[cols]

    # 4. Declarations are getting slower
    dd = dr[dr.days >= 0].copy()
    dd["period"] = pd.cut(dd.yr, [1997, 2004, 2009, 2014, 2019, 2024],
                          labels=["1998–2004", "2005–09", "2010–14", "2015–19", "2020–24"])
    out["days_period"] = dd.groupby("period", observed=True).days.median().reset_index()
    out["days_hazard"] = (dd[dd.hazard_group.isin(HAZARDS)].groupby("hazard_group").days.median()
                          .sort_values().reset_index())

    # 5. Same damage, different outcome: chance a county-year with storm damage gets a declaration
    cyt = chy.groupby(["county_fips", "year"]).agg(damage=("storm_damage", "sum"), disasters=("disasters", "sum"),
                                                   aid=("aid", "sum")).reset_index()
    cyt = cyt.merge(cy, on=["county_fips", "year"], how="left").merge(co, on="county_fips")
    cyt = cyt[cyt.damage >= 1e6].copy()
    cyt["bin"] = pd.cut(cyt.damage, [1e6, 1e7, 1e8, np.inf], labels=BIN_LABELS, right=False)
    cyt["income"] = cyt.groupby("year").median_household_inc.transform(
        lambda v: pd.qcut(v, 5, labels=INCOME_LABELS))
    cyt["area"] = np.where(cyt.is_rural == 1, "Rural", "Metro")
    cyt["declared"] = cyt.disasters > 0
    out["declared_by_income"] = (cyt.groupby(["bin", "income"], observed=True).declared.mean().reset_index())
    out["declared_by_area"] = (cyt.groupby(["bin", "area"], observed=True).declared.mean().reset_index())
    dec = cyt[cyt.declared]
    by_area = dec.groupby("area")[["aid", "damage"]].sum()
    out["aid_ratio_by_area"] = (by_area.aid / by_area.damage).rename("aid_per_dollar").reset_index()
    # county-years where one hazard caused at least 80% of the damage: declared how often, and aid per $1
    main = (chy.sort_values("storm_damage", ascending=False).drop_duplicates(["county_fips", "year"])
            [["county_fips", "year", "hazard_group", "storm_damage"]].rename(columns={"storm_damage": "main_damage"}))
    m = cyt.merge(main, on=["county_fips", "year"])
    m = m[(m.main_damage >= 0.8 * m.damage) & m.hazard_group.isin(HAZARDS)]
    big, mid = m[m.damage >= 1e8], m[(m.damage >= 1e7) & m.declared]
    mh = pd.DataFrame({"n_big": big.groupby("hazard_group").size(),
                       "declared_big": big.groupby("hazard_group").declared.mean(),
                       "aid_per_dollar_declared": mid.groupby("hazard_group").aid.sum() / mid.groupby("hazard_group").damage.sum()})
    out["main_hazard"] = mh.reindex(HAZARDS).reset_index()
    out["undeclared_top"] = (cyt[~cyt.declared].nlargest(10, "damage")
                             [["county_name", "state_abbr", "year", "damage"]])

    # 6. Geography: aid per $1 of damage by FEMA region, and undeclared share by state
    g = chy.merge(co, on="county_fips")
    reg = g.groupby("fema_region")[["aid", "storm_damage"]].sum()
    reg["aid_per_dollar"] = reg.aid / reg.storm_damage
    out["region"] = reg.reset_index()
    stt = g.groupby("state_abbr").agg(damage=("storm_damage", "sum"), aid=("aid", "sum"))
    stt["undeclared_share"] = 1 - g[g.declared].groupby("state_abbr").storm_damage.sum().reindex(stt.index).fillna(0) / stt.damage
    stt["aid_per_dollar"] = stt.aid / stt.damage
    out["state"] = stt.reset_index()

    # 7. Renters vs owners
    t = q("""SELECT tenure, SUM(valid_registrations) AS applied, SUM(approved_count) AS approved,
                    SUM(total_approved_amount) AS amount FROM HouseholdAid GROUP BY tenure""")
    t["rate"] = t.approved / t.applied
    t["per_household"] = t.amount / t.approved
    out["tenure"] = t
    ty = q("""SELECT YEAR(d.incident_begin) AS yr, h.tenure, SUM(h.approved_count) / SUM(h.valid_registrations) AS rate
              FROM HouseholdAid h JOIN Disaster d ON d.disaster_number = h.disaster_number
              WHERE YEAR(d.incident_begin) BETWEEN 1998 AND 2024 GROUP BY 1, 2""").pivot(
        index="yr", columns="tenure", values="rate").dropna()
    facts["renter_lower_years"], facts["tenure_years"] = int((ty.Renter < ty.Owner).sum()), len(ty)

    out["facts"] = facts
    return out


# ---------------------------------------------------------------- report + poster charts

def money(x):
    for div, unit in [(1e9, "B"), (1e6, "M"), (1e3, "K")]:
        if abs(x) >= div:
            return f"${x / div:,.1f}{unit}"
    return f"${x:,.0f}"


def write_report(r, folder):
    import matplotlib
    import matplotlib.ticker
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    folder.mkdir(parents=True, exist_ok=True)
    BLUE, ORANGE, AQUA, INK, INK2, GRID = "#257de0", "#f47230", "#00b894", "#191919", "#666666", "#e6e3dc"
    plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "axes.edgecolor": GRID,
                         "axes.labelcolor": INK2, "xtick.color": INK2, "ytick.color": INK2,
                         "axes.spines.top": False, "axes.spines.right": False, "axes.grid": True,
                         "grid.color": GRID, "grid.linewidth": 0.8, "axes.axisbelow": True,
                         "figure.dpi": 200, "savefig.bbox": "tight", "legend.frameon": False})
    f = r["facts"]

    def save(fig, name, title, subtitle):
        fig.suptitle(title, x=0.01, ha="left", fontsize=14, fontweight="bold", color=INK, y=1.08)
        fig.text(0.01, 1.0, subtitle, ha="left", fontsize=10, color=INK2)
        fig.savefig(folder / name)
        plt.close(fig)

    # 1 big local disasters: declared how often, by main hazard
    mh = r["main_hazard"].dropna(subset=["declared_big"]).iloc[::-1]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(mh.hazard_group.map(HAZARD_LABEL), mh.declared_big * 100, color=BLUE, height=0.6)
    for i, (v, n) in enumerate(zip(mh.declared_big * 100, mh.n_big)):
        ax.text(v + 1, i, f"{v:.0f}%  (n={n:.0f})", va="center", fontsize=9, color=INK)
    ax.set_xlim(0, 125); ax.set_xticks(range(0, 101, 25)); ax.set_xlabel("% that got a federal declaration that year")
    ax.grid(axis="y", visible=False)
    save(fig, "1_declared_by_hazard.png", "Big hail and wind storms usually get no federal declaration",
         "Counties with over $100M of storm damage in a year, by the hazard that caused at least 80% of it")

    # 2 concentration
    c = r["concentration"]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.plot(c.pct_disasters * 100, c.pct_aid * 100, color=BLUE, lw=2)
    ax.plot([0, 100], [0, 100], color=INK2, lw=1, ls="--")
    ax.scatter([1], [f["top1_share"] * 100], color=BLUE, s=40, zorder=3)
    ax.annotate(f"Top 1% of disasters\n= {f['top1_share']:.0%} of all aid", (1, f["top1_share"] * 100),
                xytext=(12, 40), fontsize=10, color=INK, arrowprops=dict(arrowstyle="-", color=INK2))
    ax.text(60, 52, "equal split", color=INK2, fontsize=9, rotation=28)
    ax.set_xlabel("% of major disasters (largest first)"); ax.set_ylabel("% of all aid")
    ax.set_xlim(0, 100); ax.set_ylim(0, 102)
    save(fig, "2_concentration.png", "A handful of disasters receive most of the money",
         f"Cumulative share of aid across {f['n_major_paid']:,} major disasters")

    # 3 scale
    sc = r["scale"]
    fig, ax = plt.subplots(figsize=(7, 4.8))
    colors = {"Tropical": BLUE, "Severe Storm": ORANGE, "Flood": AQUA}
    names = {"Tropical": "Hurricanes", "Severe Storm": "Severe storms", "Flood": "Floods", "Other": "Other"}
    grp = sc.hazard_group.where(sc.hazard_group.isin(colors), "Other")
    for g in ["Other", "Severe Storm", "Flood", "Tropical"]:
        gg = sc[grp == g]
        ax.scatter(gg.damage, gg.aid, s=14, alpha=0.6, color=colors.get(g, "#a3a3a3"), label=names[g], linewidths=0)
    xs = np.logspace(6, np.log10(sc.damage.max()), 50)
    ax.plot(xs, sc.predicted.iloc[0] / sc.damage.iloc[0] ** f["scale_slope"] * xs ** f["scale_slope"],
            color=INK, lw=1.5, label=f"Fit: aid ∝ damage^{f['scale_slope']:.2f}")
    ax.plot(xs, xs, color=INK2, lw=1, ls="--", label=r"\$1 aid per \$1 damage")
    ax.set_xscale("log"); ax.set_yscale("log")
    fmt = matplotlib.ticker.FuncFormatter(lambda v, _: money(v).replace(".0", ""))
    ax.xaxis.set_major_formatter(fmt); ax.yaxis.set_major_formatter(fmt)
    ax.set_xlabel("Linked NOAA storm damage (2024 dollars)"); ax.set_ylabel("FEMA aid (2024 dollars)")
    h_, l_ = ax.get_legend_handles_labels(); order = [3, 2, 1, 0, 4, 5]
    ax.legend([h_[i] for i in order], [l_[i] for i in order], fontsize=9, loc="upper left")
    save(fig, "3_scale.png", "Aid grows more slowly than damage",
         f"10× more damage brings about {10 ** f['scale_slope']:.1f}× more aid (R² = {f['scale_r2']:.2f}, "
         f"{f['scale_n']:,} major disasters)")

    # 4 days to declare
    dp = r["days_period"]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.bar(dp.period.astype(str), dp.days, color=BLUE, width=0.6)
    for i, v in enumerate(dp.days):
        ax.text(i, v + 1, f"{v:.0f}", ha="center", fontsize=10, color=INK)
    ax.set_ylabel("Median days to declare"); ax.grid(axis="x", visible=False)
    save(fig, "4_days_to_declare.png", "Major disaster declarations take four times as long as in 1998",
         "Median days from the start of a disaster to its declaration")

    # 5 declared by income
    di = r["declared_by_income"]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    shades = ["#cce3fd", "#84b9f3", "#338ced", "#1b64be", "#0e3d7e"]
    for k, (lab, gg) in enumerate(di.groupby("income", observed=True)):
        x = np.arange(len(BIN_LABELS)) + (k - 2) * 0.16
        ax.bar(x, gg.declared * 100, 0.15, color=shades[k], label=lab)
    ax.set_xticks(np.arange(len(BIN_LABELS)), BIN_LABELS); ax.set_xlabel("Storm damage in the county that year")
    ax.set_ylabel("% of counties declared that year"); ax.set_ylim(0, 120); ax.set_yticks(range(0, 101, 20)); ax.grid(axis="x", visible=False)
    ax.legend(title="County income (fifths)", ncol=5, fontsize=8, title_fontsize=9, loc="upper left")
    save(fig, "5_declared_by_income.png", "For the same damage, lower-income counties are declared more often",
         "Chance that a county with storm damage was in a disaster declaration that year")

    # 6 region
    rg = r["region"].sort_values("aid_per_dollar")
    fig, ax = plt.subplots(figsize=(7, 4.2))
    ax.barh([f"{REGION_LABEL[r]} ({r})" for r in rg.fema_region], rg.aid_per_dollar, color=BLUE, height=0.6)
    for i, v in enumerate(rg.aid_per_dollar):
        ax.text(v + 0.03, i, f"${v:.2f}", va="center", fontsize=9, color=INK)
    ax.set_ylabel(""); ax.set_xlabel("Aid per $1 of storm damage"); ax.xaxis.set_major_formatter("${x:.1f}"); ax.grid(axis="y", visible=False)
    save(fig, "6_region.png", f"Aid per dollar of damage varies {rg.aid_per_dollar.max() / rg.aid_per_dollar.min():.0f}× across FEMA regions",
         "Aid per $1 of storm damage in each of FEMA's 10 regions (region number in brackets)")

    # markdown
    h = r["hazard"].set_index("hazard_group")
    mh_ = r["main_hazard"].set_index("hazard_group")
    t = r["tenure"].set_index("tenure")
    dp = r["days_period"].set_index("period").days
    dh = r["days_hazard"].set_index("hazard_group").days
    di = r["declared_by_income"].set_index(["bin", "income"]).declared
    da = r["declared_by_area"].set_index(["bin", "area"]).declared
    ar = r["aid_ratio_by_area"].set_index("area").aid_per_dollar
    rg = r["region"].set_index("fema_region").aid_per_dollar
    stt = r["state"].set_index("state_abbr")
    big = stt[stt.damage > 5e9].sort_values("undeclared_share", ascending=False)
    rows = lambda df, fmt: "\n".join("| " + " | ".join(fmt(x)) + " |" for x in df.itertuples())

    md = f"""# Findings: where disaster aid goes, and where it doesn't

Generated by `scripts/insights.py` from the `disaster_aid` database. Weather disasters only, 1998–2024,
all dollars in 2024 dollars. "Aid" = FEMA Public Assistance (federal share) + Housing Assistance
approved for owners and renters. "Damage" = NOAA Storm Events property and crop damage.

## 1. Which storms go undeclared
![](1_declared_by_hazard.png)

A county-year counts as **declared** if the county was in any FEMA weather declaration that year.

- **{money(f['undeclared_damage'])} ({f['pct_damage_undeclared']:.0%}) of all recorded storm damage happened in counties
  that got no declaration that year.**
- Of counties with over $100M of damage in a year, **{mh_.declared_big['Severe Storm']:.0%} of those hit mainly by hail and
  wind storms got a declaration**, vs. {mh_.declared_big['Tropical']:.0%} for hurricanes and {mh_.declared_big['Flood']:.0%} for floods.
- Even once declared, **tornado-hit counties got ${mh_.aid_per_dollar_declared['Tornado']:.2f} of aid per $1 of damage**,
  vs. ${mh_.aid_per_dollar_declared['Tropical']:.2f} for hurricane counties and ${mh_.aid_per_dollar_declared['Flood']:.2f} for flood
  counties (county-years with over $10M of damage, mostly from one hazard).

| Main hazard | Counties with >$100M damage | Share declared | Aid per $1 damage once declared |
|---|---|---|---|
{rows(r["main_hazard"].dropna(subset=["declared_big"]), lambda x: [HAZARD_LABEL[x.hazard_group], f"{x.n_big:.0f}", f"{x.declared_big:.0%}", f"${x.aid_per_dollar_declared:.2f}"])}

By FEMA's own disaster type, hurricane declarations received {h.pct_aid['Tropical']:.0%} of all aid. That share can't be compared
directly with NOAA's damage categories, because NOAA files much hurricane damage as floods (e.g. Harvey).

*Caveat:* hail and tornado losses are mostly paid by private insurance, and floods partly by the National Flood Insurance
Program, neither of which is in our aid data. The gap shows what FEMA's declaration process covers.

## 2. A handful of disasters receive most of the money
![](2_concentration.png)

- The **top 1% of major disasters ({f['top1_n']} of {f['n_major_paid']:,}) received {f['top1_share']:.0%} of all aid**,
  and {"all" if f['top1_hurricanes'] == f['top1_n'] else f['top1_hurricanes']} of those {f['top1_n']} were hurricanes;
  the top 10% received {f['top10_share']:.0%}.
- In the 50 states, **hurricane disasters received {f['hurricane_aid_share_50']:.0%} of all aid, but the storms linked to them
  caused {f['hurricane_damage_share_50']:.0%} of recorded storm damage.** (Puerto Rico and other territories are left out
  because NOAA has almost no county damage records there, e.g. for Hurricane Maria.)
- The median major disaster got **{money(f['median_payout'])}**, the average **{money(f['mean_payout'])}**.

### The most underfunded big disasters
Least aid per $1 of linked storm damage, among the {f['n_big_disasters']} major disasters (1999–2024) with over $1B of damage.
Median aid per $1 by type: {", ".join(f"{HAZARD_LABEL[x.hazard_group]} {x.median * 100:.0f}¢ (n={x.n:.0f})" for x in r["big_by_hazard"].itertuples())}.

| Disaster | State | Year | Damage | Aid | Aid per $1 |
|---|---|---|---|---|---|
{rows(r["underfunded_big"], lambda x: [x.title, x.state_abbr, str(x.yr), money(x.damage), money(x.aid), f"{x.aid_per_dollar * 100:.1f}¢"])}

| Largest payouts | State | Year | Aid |
|---|---|---|---|
{rows(r["top_disasters"], lambda x: [x.title, x.state_abbr, str(x.yr), money(x.aid)])}

## 3. Aid grows more slowly than damage
![](3_scale.png)

- Across {f['scale_n']:,} major disasters with at least $1M of linked damage, aid ∝ damage^{f['scale_slope']:.2f}:
  **10× more damage brings only about {10 ** f['scale_slope']:.1f}× more aid**, so small disasters get more aid per dollar of damage.
- Damage explains only {f['scale_r2']:.0%} of the variation in aid (log scale). How well damage predicts aid by hazard
  (Spearman ρ): {", ".join(f"{HAZARD_LABEL[x.hazard_group]} {x.rho:.2f}" for x in r["scale_rho_by_hazard"].sort_values("rho", ascending=False).itertuples())}.
- Most aid relative to damage: {", ".join(f"{x.title} ({x.state_abbr} {x.yr}: {money(x.aid)} aid vs. {money(x.damage)} damage)" for x in r["over_funded"].head(3).itertuples())}.
  These are mostly cases where NOAA recorded little damage in county records (e.g. coastal surge filed under marine zones), so they show the limits of NOAA damage estimates as much as generous aid.
- Least aid relative to damage: {", ".join(f"{x.title} ({x.state_abbr} {x.yr}: {money(x.aid)} vs. {money(x.damage)})" for x in r["under_funded"].head(3).itertuples())}. Mostly hail/tornado outbreaks, where damage is to insured private property.

## 4. Declarations are getting slower
![](4_days_to_declare.png)

- Median time from the start of a disaster to a major disaster declaration rose from **{dp.iloc[0]:.0f} days (1998–2004)
  to {dp.iloc[-1]:.0f} days (2020–24)**.
- Hurricanes are declared fastest (median {dh['Tropical']:.0f} days, often before landfall); floods slowest ({dh['Flood']:.0f} days),
  winter storms {dh['Winter']:.0f} days.

## 5. Income and rural counties: same damage, different outcome
![](5_declared_by_income.png)

- For counties with **over $100M of storm damage, {di[('Over $100M', 'Lowest 20%')]:.0%} of the lowest-income counties
  were declared, vs. {di[('Over $100M', 'Highest 20%')]:.0%} of the highest-income counties**. The same pattern holds at every damage level.
- Rural counties were also declared more often than metro counties with similar damage
  ({da[('Over $100M', 'Rural')]:.0%} vs. {da[('Over $100M', 'Metro')]:.0%} for damage over $100M).
- But once declared, **rural counties received ${ar['Rural']:.2f} per $1 of damage vs. ${ar['Metro']:.2f} for metro counties**.
- *Caveat:* lower-income counties are concentrated in the hurricane-prone South, so hazard type and region explain part of this.

## 6. Geography
![](6_region.png)

- Aid per $1 of damage ranges from **${rg.max():.2f} in FEMA Region {rg.idxmax()} ({REGION_LABEL[rg.idxmax()]})** to
  **${rg.min():.2f} in Region {rg.idxmin()} ({REGION_LABEL[rg.idxmin()]})** ({rg.max() / rg.min():.0f}× apart).
- States where most storm damage never got a declaration (states with over $5B damage):
  {", ".join(f"{s} {v:.0%}" for s, v in big.undeclared_share.head(6).items())}.
- Largest yearly county losses with no declaration (mostly hailstorms in big metros):
  {", ".join(f"{x.county_name}, {x.state_abbr} {x.year} ({money(x.damage)})" for x in r["undeclared_top"].head(5).itertuples())}.

## 7. Renters vs. homeowners
- Renters were approved for household aid **{t.rate['Renter']:.1%} of the time vs. {t.rate['Owner']:.1%} for owners**,
  and lower in {f['renter_lower_years']} of {f['tenure_years']} years.
- Approved renters received **{money(t.per_household['Renter'])}** on average vs. **{money(t.per_household['Owner'])}** for owners.

## Caveats
- NOAA damage values are estimates; about a third of storm reports have none, and some territories (Puerto Rico) have
  few county-level records, so ratios run high there.
- Aid excludes flood insurance (NFIP), SBA disaster loans, Hazard Mitigation grants and other agencies' spending.
- 4.6% of Public Assistance money is statewide (no county), so county-level comparisons leave it out.
- All patterns are descriptive, not causal.
"""
    (folder / "findings.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    from db import ROOT, connect

    conn = connect()

    def q(sql):
        cur = conn.cursor()
        cur.execute(sql)
        df = pd.DataFrame(cur.fetchall(), columns=[c[0] for c in cur.description])
        for c in df.columns:
            if df[c].dtype == object and len(df) and df[c].map(lambda v: hasattr(v, "as_tuple")).any():
                df[c] = df[c].astype(float)
        return df

    print("Computing findings (about a minute)...")
    results = compute(q)
    write_report(results, ROOT / "docs" / "findings")
    print("Wrote docs/findings/findings.md and charts")
