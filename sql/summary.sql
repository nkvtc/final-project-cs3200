-- Reporting table: totals per county, year and hazard group, built from the views.
-- The front end reads this so the maps load instantly instead of scanning millions of rows.
DROP TABLE IF EXISTS CountyHazardYear;
CREATE TABLE CountyHazardYear (
    county_fips     CHAR(5)       NOT NULL,
    year            SMALLINT      NOT NULL,
    hazard_group    VARCHAR(20)   NOT NULL,
    storm_events    INT           NOT NULL DEFAULT 0,
    storm_damage    DECIMAL(16,2) NOT NULL DEFAULT 0,  -- 2024 dollars
    storm_deaths    INT           NOT NULL DEFAULT 0,
    disasters       INT           NOT NULL DEFAULT 0,  -- declarations that included this county
    public_aid      DECIMAL(16,2) NOT NULL DEFAULT 0,  -- 2024 dollars
    household_aid   DECIMAL(16,2) NOT NULL DEFAULT 0,  -- 2024 dollars
    PRIMARY KEY (county_fips, year, hazard_group),
    FOREIGN KEY (county_fips) REFERENCES County(county_fips)
);

INSERT INTO CountyHazardYear (county_fips, year, hazard_group, storm_events, storm_damage, storm_deaths)
SELECT county_fips, year, hazard_group, COUNT(*), COALESCE(SUM(damage_2024), 0), SUM(deaths)
FROM v_storm_damage
GROUP BY county_fips, year, hazard_group;

INSERT INTO CountyHazardYear (county_fips, year, hazard_group, disasters)
SELECT dc.county_fips, YEAR(d.incident_begin), it.hazard_group, COUNT(*) AS n
FROM DisasterCounty dc
JOIN Disaster d      ON d.disaster_number = dc.disaster_number
JOIN IncidentType it ON it.incident_type = d.incident_type
GROUP BY dc.county_fips, YEAR(d.incident_begin), it.hazard_group
ON DUPLICATE KEY UPDATE disasters = VALUES(disasters);

INSERT INTO CountyHazardYear (county_fips, year, hazard_group, public_aid)
SELECT county_fips, year, hazard_group, SUM(federal_share_2024) AS amt
FROM v_public_aid WHERE county_fips IS NOT NULL
GROUP BY county_fips, year, hazard_group
ON DUPLICATE KEY UPDATE public_aid = VALUES(public_aid);

INSERT INTO CountyHazardYear (county_fips, year, hazard_group, household_aid)
SELECT county_fips, year, hazard_group, SUM(approved_2024) AS amt
FROM v_household_aid WHERE county_fips IS NOT NULL
GROUP BY county_fips, year, hazard_group
ON DUPLICATE KEY UPDATE household_aid = VALUES(household_aid);
