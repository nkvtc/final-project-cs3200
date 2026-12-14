"""builds the whole database from data/processed/ (run clean_data.py first)

    python scripts/load_database.py

makes the tables, loads every csv, then runs the rest of the files in sql/ in order
it starts over from scratch every time and takes about 5-10 minutes
"""
import time

import pandas as pd

from db import ROOT, connect

PROCESSED = ROOT / "data" / "processed"
SQL = ROOT / "sql"

# which csv goes in which table, the order matters because of the foreign keys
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
    """runs everything in a .sql file one statement at a time"""
    text = "\n".join(line for line in path.read_text().splitlines() if not line.strip().startswith("--"))
    # the stored procedures have ; inside them, so those get split on // instead
    text, _, routines = text.partition("DELIMITER //")
    for stmt in text.split(";\n") + routines.replace("DELIMITER ;", "").split("//"):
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
    run_sql_file(cur, SQL / "1_create_tables.sql")  # deletes the old database and starts over
    conn.database = "disaster_aid"

    print("Loading data")
    for csv_name, table in TABLES:
        load_csv(conn, cur, csv_name, table)

    for step, f in [("Linking storms to disasters", "2_link_storms.sql"),
                    ("Creating views", "3_views.sql"),
                    ("Building summary table", "4_summary_table.sql"),
                    ("Creating stored procedures", "5_stored_procedures.sql")]:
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
