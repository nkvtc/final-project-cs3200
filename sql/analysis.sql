-- Research question queries. Run after load_database.py (e.g. paste into VS Code's MySQL extension
-- or run: mysql -u root -p disaster_aid < sql/analysis.sql). Dollars are 2024 dollars.
USE disaster_aid;

-- Q1. Which hazard types cause the most storm damage, and which get the most aid?
SELECT hazard_group,
       ROUND(SUM(storm_damage) / 1e9, 1)                 AS damage_billions,
       ROUND(SUM(public_aid + household_aid) / 1e9, 1)   AS aid_billions
FROM CountyHazardYear
GROUP BY hazard_group
ORDER BY damage_billions DESC;

-- Q2. Aid per dollar of storm damage, by state (weather hazards only)
SELECT s.state_abbr,
       ROUND(SUM(t.storm_damage) / 1e9, 2)                               AS damage_billions,
       ROUND(SUM(t.public_aid + t.household_aid) / 1e9, 2)               AS aid_billions,
       ROUND(SUM(t.public_aid + t.household_aid) / SUM(t.storm_damage), 2) AS aid_per_dollar
FROM CountyHazardYear t
JOIN County c ON c.county_fips = t.county_fips
JOIN State s  ON s.state_fips = c.state_fips
WHERE t.hazard_group NOT IN ('Non-weather', 'Geologic')
GROUP BY s.state_abbr
HAVING SUM(t.storm_damage) > 0
ORDER BY aid_per_dollar DESC;

-- Q3. Days from the start of a disaster to its declaration, by year (major disasters)
SELECT YEAR(incident_begin) AS year,
       COUNT(*)                         AS disasters,
       ROUND(AVG(days_to_declare), 1)   AS avg_days,
       MAX(days_to_declare)             AS max_days
FROM v_disaster_summary
WHERE declaration_type = 'DR' AND days_to_declare >= 0
GROUP BY YEAR(incident_begin)
ORDER BY year;

-- Q4. Aid per dollar of damage for rural vs. metro counties, by income group
WITH county_totals AS (
    SELECT t.county_fips,
           SUM(t.storm_damage)                 AS damage,
           SUM(t.public_aid + t.household_aid) AS aid
    FROM CountyHazardYear t
    WHERE t.hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY t.county_fips
    HAVING SUM(t.storm_damage) > 0
),
county_income AS (
    SELECT county_fips, AVG(median_household_inc) AS income
    FROM CountyYear GROUP BY county_fips
)
SELECT CASE WHEN c.is_rural = 1 THEN 'Rural' ELSE 'Metro' END AS area,
       NTILE_GROUP.income_group,
       COUNT(*)                                AS counties,
       ROUND(SUM(ct.aid) / SUM(ct.damage), 2)  AS aid_per_dollar
FROM county_totals ct
JOIN County c ON c.county_fips = ct.county_fips
JOIN (SELECT county_fips, NTILE(5) OVER (ORDER BY income) AS income_group FROM county_income) NTILE_GROUP
     ON NTILE_GROUP.county_fips = ct.county_fips
GROUP BY area, NTILE_GROUP.income_group
ORDER BY area, NTILE_GROUP.income_group;   -- income_group 1 = lowest-income fifth

-- Q5. Household aid approval rate, owners vs. renters, by year
SELECT year, tenure,
       SUM(valid_registrations)                                AS applied,
       SUM(approved_count)                                     AS approved,
       ROUND(SUM(approved_count) / SUM(valid_registrations), 3) AS approval_rate
FROM v_household_aid
GROUP BY year, tenure
ORDER BY year, tenure;

-- Bonus: the 10 disasters with the most aid
SELECT disaster_number, title, state_abbr, incident_begin, days_to_declare,
       ROUND((public_aid_2024 + household_aid_2024) / 1e9, 2) AS total_aid_billions
FROM v_disaster_summary
ORDER BY public_aid_2024 + household_aid_2024 DESC
LIMIT 10;

-- Q6. Big local disasters (over $100M of damage in a county-year, at least 80% from one hazard): how often declared?
WITH cy AS (
  SELECT hazard_group, storm_damage,
         SUM(storm_damage) OVER w AS total,
         SUM(disasters)    OVER w AS disasters,
         RANK() OVER (PARTITION BY county_fips, year ORDER BY storm_damage DESC) AS r
  FROM CountyHazardYear
  WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
  WINDOW w AS (PARTITION BY county_fips, year))
SELECT hazard_group, COUNT(*) AS counties, ROUND(AVG(disasters > 0), 2) AS share_declared
FROM cy
WHERE r = 1 AND storm_damage >= 0.8 * total AND total >= 1e8
GROUP BY hazard_group
ORDER BY share_declared DESC;

-- Q7. Once declared, aid per $1 of damage by main hazard (county-years with over $10M of damage)
WITH cy AS (
  SELECT hazard_group, storm_damage,
         SUM(storm_damage) OVER w                AS total,
         SUM(disasters)    OVER w                AS disasters,
         SUM(public_aid + household_aid) OVER w  AS aid,
         RANK() OVER (PARTITION BY county_fips, year ORDER BY storm_damage DESC) AS r
  FROM CountyHazardYear
  WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
  WINDOW w AS (PARTITION BY county_fips, year))
SELECT hazard_group, ROUND(SUM(aid) / SUM(total), 2) AS aid_per_dollar
FROM cy
WHERE r = 1 AND storm_damage >= 0.8 * total AND total >= 1e7 AND disasters > 0
GROUP BY hazard_group
ORDER BY aid_per_dollar DESC;

-- Q8. The most underfunded big disasters: least aid per $1 of linked damage (over $1B of damage)
SELECT s.title, s.state_abbr, YEAR(s.incident_begin) AS yr,
       ROUND(l.damage / 1e9, 2)                                          AS damage_billions,
       ROUND((s.public_aid_2024 + s.household_aid_2024) / 1e9, 3)        AS aid_billions,
       ROUND((s.public_aid_2024 + s.household_aid_2024) / l.damage, 3)   AS aid_per_dollar
FROM v_disaster_summary s
JOIN (SELECT l.disaster_number, SUM(v.damage_2024) AS damage
      FROM EventDisasterLink l
      JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
      GROUP BY l.disaster_number) l ON l.disaster_number = s.disaster_number
WHERE s.declaration_type = 'DR' AND l.damage >= 1e9 AND YEAR(s.incident_begin) >= 1999
ORDER BY aid_per_dollar
LIMIT 10;
