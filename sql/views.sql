-- Reusable views. All dollar amounts ending in _2024 are adjusted for inflation to 2024 dollars.

-- Multiply a dollar amount from (year, month) by this factor to get 2024 dollars
CREATE OR REPLACE VIEW v_cpi_factor AS
SELECT c.year, c.month,
       (SELECT AVG(cpi_u) FROM Cpi WHERE year = 2024) / c.cpi_u AS factor
FROM Cpi c;

-- Storm damage per county, in 2024 dollars
CREATE OR REPLACE VIEW v_storm_damage AS
SELECT sec.county_fips, sec.event_id, se.event_type, et.incident_type,
       COALESCE(it.hazard_group, 'Other weather') AS hazard_group,
       YEAR(se.begin_date) AS year, se.begin_date,
       sec.damage_share * f.factor AS damage_2024,
       se.deaths, se.injuries
FROM StormEventCounty sec
JOIN StormEvent se ON se.event_id = sec.event_id
JOIN EventType et  ON et.event_type = se.event_type
LEFT JOIN IncidentType it ON it.incident_type = et.incident_type
JOIN v_cpi_factor f ON f.year = YEAR(se.begin_date) AND f.month = MONTH(se.begin_date);

-- Public Assistance aid with disaster info, in 2024 dollars
CREATE OR REPLACE VIEW v_public_aid AS
SELECT a.project_id, a.disaster_number, a.county_fips, d.state_fips, d.incident_type, it.hazard_group,
       YEAR(d.incident_begin) AS year, a.category_code,
       a.federal_share * f.factor AS federal_share_2024
FROM AidProject a
JOIN Disaster d      ON d.disaster_number = a.disaster_number
JOIN IncidentType it ON it.incident_type = d.incident_type
JOIN v_cpi_factor f  ON f.year = YEAR(d.declaration_date) AND f.month = MONTH(d.declaration_date);

-- Household aid with disaster info, in 2024 dollars
CREATE OR REPLACE VIEW v_household_aid AS
SELECT h.*, d.state_fips, d.incident_type, it.hazard_group, YEAR(d.incident_begin) AS year,
       h.total_approved_amount * f.factor AS approved_2024
FROM HouseholdAid h
JOIN Disaster d      ON d.disaster_number = h.disaster_number
JOIN IncidentType it ON it.incident_type = d.incident_type
JOIN v_cpi_factor f  ON f.year = YEAR(d.declaration_date) AND f.month = MONTH(d.declaration_date);

-- One row per disaster: when it happened, how fast it was declared, how much aid it got
CREATE OR REPLACE VIEW v_disaster_summary AS
SELECT d.disaster_number, d.title, s.state_abbr, d.declaration_type, d.incident_type, it.hazard_group,
       d.incident_begin, d.incident_end, d.declaration_date,
       DATEDIFF(d.declaration_date, d.incident_begin) AS days_to_declare,
       (SELECT COUNT(*) FROM DisasterCounty dc WHERE dc.disaster_number = d.disaster_number) AS counties,
       (SELECT COALESCE(SUM(federal_share_2024), 0) FROM v_public_aid p WHERE p.disaster_number = d.disaster_number) AS public_aid_2024,
       (SELECT COALESCE(SUM(approved_2024), 0) FROM v_household_aid h WHERE h.disaster_number = d.disaster_number) AS household_aid_2024
FROM Disaster d
JOIN State s         ON s.state_fips = d.state_fips
JOIN IncidentType it ON it.incident_type = d.incident_type;
