# Final submission

Jack Dushey, Nikita Kudrin, Akin Nayyar, Noah Torres

| File | What it is |
|---|---|
| `groupXX_report.pdf` | final report (the `.docx` is the same thing but editable) |
| `groupXX_queries_and_output.pdf` | our 13 queries with the question and output for each one |
| `groupXX_code.zip` | all the sql files, python scripts and the app |
| `groupXX_database_backup.zip` | full backup of the database |
| `sql/` | the same sql files that are in the code zip, so you can read them here |

## The sql files, in the order they run

| File | What it does |
|---|---|
| `1_create_tables.sql` | makes the database and the tables |
| `2_link_storms.sql` | matches storms to disasters by county and date |
| `3_views.sql` | views that put everything in 2024 dollars |
| `4_summary_table.sql` | totals for each county, year and storm type |
| `5_stored_procedures.sql` | one function and two stored procedures |
| `6_queries.sql` | the 13 queries |

The data has to be loaded between step 1 and step 2. `scripts/load_database.py` does that and runs steps 1-5.
The fastest way to get the whole database is to restore the backup:

```
mysql -u root -p < disaster_aid_backup.sql
```

Then run the queries:

```
mysql -u root -p disaster_aid < 6_queries.sql
```
