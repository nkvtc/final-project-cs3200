# Final submission

Group 20: Jack Dushey, Nikita Kudrin, Akin Nayyar, Noah Torres

| File | What it is |
|---|---|
| `group20_report.pdf` | final report (the `.docx` is the same thing but editable) |
| `group20_queries_and_output.pdf` | our 13 queries with the question and output for each one |
| `group20_code.zip` | all the sql files, python scripts and the app |
| `group20_backup.zip` | full backup of the database |
| `sql/` | the same sql files that are in the code zip, so you can read them here |

## The sql files, in the order they run

| File | What it does |
|---|---|
| `tables.sql` | makes the database and the tables |
| `link_storms.sql` | matches storms to disasters by county and date |
| `views.sql` | views that put everything in 2024 dollars |
| `summary.sql` | totals for each county, year and storm type |
| `procedures.sql` | one function and two stored procedures |
| `queries.sql` | the 13 queries |

The data has to be loaded after `tables.sql` and before `link_storms.sql`. `scripts/load_database.py` does that and runs everything except the queries.
The fastest way to get the whole database is to restore the backup:

```
mysql -u root -p < disaster_aid_backup.sql
```

Then run the queries:

```
mysql -u root -p disaster_aid < queries.sql
```
