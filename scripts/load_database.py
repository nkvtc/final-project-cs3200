"""Build the MySQL database from data/processed/ (run clean_data.py first).

    python scripts/load_database.py

Steps: create tables (sql/schema.sql) -> load every CSV -> link storms to disasters
(sql/link_storms.sql) -> create views (sql/views.sql) -> build the summary table (sql/summary.sql).
Re-running starts from scratch. Takes about 5-10 minutes.
"""
import time

import pandas as pd

from db import ROOT, connect

PROCESSED = ROOT / "data" / "processed"
SQL = ROOT / "sql"

# CSV file -> table, in an order that respects foreign keys
TABLES = [
    ("state", "State"), ("county", "County"), ("county_year", "CountyYear"),
    ("incident_type", "IncidentType"), ("event_type", "EventType"),
    ("damage_category", "DamageCategory"), ("cpi", "Cpi"),
    ("storm_event", "StormEvent"), ("storm_event_county", "StormEventCounty"),
    ("disaster", "Disaster"), ("disaster_county", "DisasterCounty"),
    ("aid_project", "AidProject"), ("household_aid", "HouseholdAid"),
]
BATCH = 20_000


def run_sql_file(cur, path):
    """Run every statement in a .sql file (statements end with ';' at the end of a line)."""
    text = "\n".join(line for line in path.read_text().splitlines() if not line.strip().startswith("--"))
    for stmt in text.split(";\n"):
        if stmt.strip():
            cur.execute(stmt)


def load_csv(conn, cur, csv_name, table):
    df = pd.read_csv(PROCESSED / f"{csv_name}.csv", dtype=str, keep_default_na=False)
    rows = [tuple(v if v != "" else None for v in r) for r in df.itertuples(index=False)]
    cols = ", ".join(df.columns)
    marks = ", ".join(["%s"] * len(df.columns))
    sql = f"INSERT INTO {table} ({cols}) VALUES ({marks})"
    t0 = time.time()
    for i in range(0, len(rows), BATCH):
        cur.executemany(sql, rows[i:i + BATCH])
        conn.commit()
    print(f"  {table:20} {len(rows):>10,} rows  {time.time() - t0:5.0f}s")


def main():
    t_start = time.time()
    conn = connect(database=None)
    cur = conn.cursor()

    print("Creating tables")
    run_sql_file(cur, SQL / "schema.sql")  # drops and recreates the database
    conn.database = "disaster_aid"

    print("Loading data")
    for csv_name, table in TABLES:
        load_csv(conn, cur, csv_name, table)

    for step, f in [("Linking storms to disasters", "link_storms.sql"),
                    ("Creating views", "views.sql"),
                    ("Building summary table", "summary.sql")]:
        t0 = time.time()
        print(step, end=" ", flush=True)
        run_sql_file(cur, SQL / f)
        conn.commit()
        print(f"({time.time() - t0:.0f}s)")

    cur.execute("SELECT COUNT(*) FROM EventDisasterLink")
    print(f"  storm-disaster links: {cur.fetchone()[0]:,}")
    conn.close()
    print(f"done in {(time.time() - t_start) / 60:.1f} min")


if __name__ == "__main__":
    main()
