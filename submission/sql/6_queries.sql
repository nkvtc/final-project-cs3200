-- step 6: the queries for our report, run everything else first
-- all the money is in 2024 dollars
-- damage is property damage from noaa, aid is fema public assistance plus aid to households
-- we leave out earthquakes and anything that isn't weather, like covid
USE disaster_aid;

-- q1. when one type of storm does over $100 million in damage to a county, how often does that county get declared?
-- we go by whichever storm type did at least 80% of the damage that year
-- it counts as declared if the county was in any weather declaration that year, since noaa and fema don't always call the same storm the same thing
WITH cy AS (
    SELECT hazard_group, storm_damage,
           SUM(storm_damage) OVER w AS total,
           SUM(disasters)    OVER w AS declarations,
           ROW_NUMBER() OVER (PARTITION BY county_fips, year ORDER BY storm_damage DESC) AS r
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    WINDOW w AS (PARTITION BY county_fips, year)
)
SELECT hazard_group                                                       AS main_hazard,
       COUNT(*)                                                           AS county_years,
       ROUND(100 * AVG(declarations > 0))                                 AS pct_declared,
       ROUND(SUM(IF(declarations = 0, total, 0)) / 1e9, 1)                AS undeclared_damage_billions
FROM cy
WHERE r = 1 AND total >= 1e8 AND storm_damage >= 0.8 * total
  AND hazard_group IN ('Tropical', 'Flood', 'Severe Storm', 'Tornado', 'Fire', 'Winter')
GROUP BY hazard_group
ORDER BY pct_declared DESC;

-- q2. which states have the most damage that never got a declaration? (only states with over $5 billion in damage)
WITH cy AS (
    SELECT county_fips, year, SUM(storm_damage) AS damage, SUM(disasters) AS declarations
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
)
SELECT s.state_name,
       ROUND(SUM(cy.damage) / 1e9, 1)                                                  AS damage_billions,
       ROUND(SUM(IF(cy.declarations = 0, cy.damage, 0)) / 1e9, 1)                      AS undeclared_billions,
       ROUND(100 * SUM(IF(cy.declarations = 0, cy.damage, 0)) / SUM(cy.damage))        AS pct_undeclared
FROM cy
JOIN County c ON c.county_fips = cy.county_fips
JOIN State s  ON s.state_fips = c.state_fips
GROUP BY s.state_name
HAVING SUM(cy.damage) > 5e9
ORDER BY SUM(IF(cy.declarations = 0, cy.damage, 0)) / SUM(cy.damage) DESC
LIMIT 10;

-- q3. what were the biggest losses that got no declaration at all, and what was the worst storm in each one?
WITH undeclared AS (
    SELECT county_fips, year, SUM(storm_damage) AS damage
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
    HAVING SUM(disasters) = 0
    ORDER BY damage DESC
    LIMIT 8
)
SELECT c.county_name, s.state_abbr, u.year,
       ROUND(u.damage / 1e9, 2) AS damage_billions,
       top.event_type           AS worst_storm,
       DATE(top.begin_date)     AS storm_date,
       ROUND(top.damage_2024 / 1e9, 2) AS storm_billions
FROM undeclared u
JOIN County c ON c.county_fips = u.county_fips
JOIN State s  ON s.state_fips = c.state_fips
JOIN LATERAL (SELECT v.event_type, v.begin_date, v.damage_2024
              FROM v_storm_damage v
              WHERE v.county_fips = u.county_fips AND v.year = u.year
              ORDER BY v.damage_2024 DESC
              LIMIT 1) top
ORDER BY u.damage DESC;

-- q4. how much of the aid goes to just the biggest disasters? (top 1%, 5%, 10% and 50%)
WITH ranked AS (
    SELECT s.hazard_group,
           s.public_aid_2024 + s.household_aid_2024                                         AS aid,
           ROW_NUMBER() OVER (ORDER BY s.public_aid_2024 + s.household_aid_2024 DESC)       AS rnk,
           COUNT(*) OVER ()                                                                 AS n,
           SUM(s.public_aid_2024 + s.household_aid_2024) OVER ()                            AS total
    FROM v_disaster_summary s
    WHERE s.declaration_type = 'DR' AND s.hazard_group NOT IN ('Non-weather', 'Geologic')
      AND s.public_aid_2024 + s.household_aid_2024 > 0
)
SELECT tier.pct                                                  AS top_pct_of_disasters,
       COUNT(*)                                                  AS disasters,
       SUM(hazard_group = 'Tropical')                            AS hurricanes,
       ROUND(SUM(aid) / 1e9, 1)                                  AS aid_billions,
       ROUND(100 * SUM(aid) / MAX(total))                        AS pct_of_all_aid
FROM ranked
JOIN (SELECT 1 AS pct UNION ALL SELECT 5 UNION ALL SELECT 10 UNION ALL SELECT 50 UNION ALL SELECT 100) tier
  ON ranked.rnk <= FLOOR(ranked.n * tier.pct / 100)
GROUP BY tier.pct
ORDER BY tier.pct;

-- q5. the top 1% is 14 disasters, so how much of the damage did those 14 actually cause?
-- some storms match more than one of the 14, so we only count each storm once
WITH top14 AS (
    SELECT disaster_number, public_aid_2024 + household_aid_2024 AS aid
    FROM v_disaster_summary
    WHERE declaration_type = 'DR' AND hazard_group NOT IN ('Non-weather', 'Geologic')
    ORDER BY aid DESC
    LIMIT 14
),
top_storms AS (
    SELECT DISTINCT l.event_id, l.county_fips
    FROM EventDisasterLink l
    JOIN top14 USING (disaster_number)
),
sums AS (
    SELECT (SELECT SUM(aid) FROM top14) AS top_aid,
           (SELECT SUM(public_aid_2024 + household_aid_2024) FROM v_disaster_summary
            WHERE declaration_type = 'DR' AND hazard_group NOT IN ('Non-weather', 'Geologic')) AS all_aid,
           (SELECT SUM(v.damage_2024) FROM top_storms t
            JOIN v_storm_damage v ON v.event_id = t.event_id AND v.county_fips = t.county_fips) AS top_damage,
           (SELECT SUM(storm_damage) FROM CountyHazardYear
            WHERE hazard_group NOT IN ('Non-weather', 'Geologic')) AS all_damage
)
SELECT 'Top 14 disasters' AS disasters,
       ROUND(top_aid / 1e9) AS aid_billions,     ROUND(100 * top_aid / all_aid) AS pct_of_aid,
       ROUND(top_damage / 1e9) AS damage_billions, ROUND(100 * top_damage / all_damage) AS pct_of_damage,
       ROUND(top_aid / top_damage, 2) AS aid_per_dollar
FROM sums
UNION ALL
SELECT 'Everything else',
       ROUND((all_aid - top_aid) / 1e9),         ROUND(100 * (all_aid - top_aid) / all_aid),
       ROUND((all_damage - top_damage) / 1e9),   ROUND(100 * (all_damage - top_damage) / all_damage),
       ROUND((all_aid - top_aid) / (all_damage - top_damage), 2)
FROM sums;

-- q6. which big disasters (over $1 billion in damage) got the least aid for how much damage they did?
WITH linked AS (
    SELECT l.disaster_number, COUNT(DISTINCT l.event_id) AS storm_reports, SUM(v.damage_2024) AS damage
    FROM EventDisasterLink l
    JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
    GROUP BY l.disaster_number
    HAVING SUM(v.damage_2024) >= 1e9
)
SELECT s.disaster_number, s.title, s.state_abbr AS state, YEAR(s.incident_begin) AS year, l.storm_reports,
       ROUND(l.damage / 1e9, 2)                                                     AS damage_billions,
       ROUND((s.public_aid_2024 + s.household_aid_2024) / 1e6, 1)                   AS aid_millions,
       ROUND(100 * (s.public_aid_2024 + s.household_aid_2024) / l.damage, 1)        AS cents_per_dollar
FROM linked l
JOIN v_disaster_summary s ON s.disaster_number = l.disaster_number
WHERE s.declaration_type = 'DR' AND YEAR(s.incident_begin) >= 1999
ORDER BY (s.public_aid_2024 + s.household_aid_2024) / l.damage
LIMIT 8;

-- q7. what's the median aid per dollar of damage for each type of disaster?
-- mysql doesn't have a median function, so we number the rows and take the middle one (or the middle two)
WITH big AS (
    SELECT s.hazard_group, (s.public_aid_2024 + s.household_aid_2024) / l.damage AS ratio
    FROM v_disaster_summary s
    JOIN (SELECT l.disaster_number, SUM(v.damage_2024) AS damage
          FROM EventDisasterLink l
          JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
          GROUP BY l.disaster_number) l ON l.disaster_number = s.disaster_number
    WHERE s.declaration_type = 'DR' AND l.damage >= 1e9 AND YEAR(s.incident_begin) >= 1999
),
ordered AS (
    SELECT hazard_group, ratio,
           ROW_NUMBER() OVER (PARTITION BY hazard_group ORDER BY ratio) AS r,
           COUNT(*)     OVER (PARTITION BY hazard_group)                AS n
    FROM big
)
SELECT hazard_group, MAX(n) AS big_disasters, ROUND(100 * AVG(ratio), 1) AS median_cents_per_dollar
FROM ordered
WHERE r IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
GROUP BY hazard_group
ORDER BY median_cents_per_dollar DESC;

-- q8. are disasters taking longer to get declared than they used to?
-- mysql doesn't have a median function, so we number the rows and take the middle one
WITH d AS (
    SELECT CASE WHEN YEAR(d.incident_begin) <= 2004 THEN '1998-2004'
                WHEN YEAR(d.incident_begin) <= 2009 THEN '2005-2009'
                WHEN YEAR(d.incident_begin) <= 2014 THEN '2010-2014'
                WHEN YEAR(d.incident_begin) <= 2019 THEN '2015-2019'
                ELSE '2020-2024' END AS period,
           DATEDIFF(d.declaration_date, d.incident_begin) AS days
    FROM Disaster d
    JOIN IncidentType it ON it.incident_type = d.incident_type
    WHERE d.declaration_type = 'DR' AND it.hazard_group NOT IN ('Non-weather', 'Geologic')
      AND YEAR(d.incident_begin) BETWEEN 1998 AND 2024 AND d.declaration_date >= d.incident_begin
),
ordered AS (
    SELECT period, days,
           ROW_NUMBER() OVER (PARTITION BY period ORDER BY days) AS r,
           COUNT(*)     OVER (PARTITION BY period)               AS n
    FROM d
)
SELECT period, MAX(n) AS major_disasters, ROUND(AVG(days)) AS median_days_to_declare
FROM ordered
WHERE r IN (FLOOR((n + 1) / 2), CEIL((n + 1) / 2))
GROUP BY period
ORDER BY period;

-- q9. if two counties have about the same damage, does the poorer one get declared less often?
-- we split the counties into 5 income groups each year
WITH cy AS (
    SELECT t.county_fips, t.year, SUM(t.storm_damage) AS damage, SUM(t.disasters) AS declarations
    FROM CountyHazardYear t
    WHERE t.hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY t.county_fips, t.year
    HAVING SUM(t.storm_damage) >= 1e6
),
grouped AS (
    SELECT cy.*, NTILE(5) OVER (PARTITION BY cy.year ORDER BY y.median_household_inc) AS income_fifth
    FROM cy
    JOIN CountyYear y ON y.county_fips = cy.county_fips AND y.year = cy.year
    WHERE y.median_household_inc IS NOT NULL
)
SELECT income_fifth,                                   -- 1 is the lowest income group
       ROUND(100 * AVG(CASE WHEN damage <  1e7                   THEN declarations > 0 END)) AS pct_declared_1_to_10M,
       ROUND(100 * AVG(CASE WHEN damage >= 1e7 AND damage < 1e8  THEN declarations > 0 END)) AS pct_declared_10_to_100M,
       ROUND(100 * AVG(CASE WHEN damage >= 1e8                   THEN declarations > 0 END)) AS pct_declared_over_100M
FROM grouped
GROUP BY income_fifth
ORDER BY income_fifth;

-- q10. once a county is declared, do rural counties get as much aid per dollar of damage as metro ones?
SELECT CASE WHEN c.is_rural = 1 THEN 'Rural' ELSE 'Metro' END AS area,
       COUNT(*)                                    AS declared_county_years,
       ROUND(SUM(cy.damage) / 1e9, 1)              AS damage_billions,
       ROUND(SUM(cy.aid) / 1e9, 1)                 AS aid_billions,
       ROUND(SUM(cy.aid) / SUM(cy.damage), 2)      AS aid_per_dollar
FROM (SELECT county_fips, year, SUM(storm_damage) AS damage, SUM(public_aid + household_aid) AS aid
      FROM CountyHazardYear
      WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
      GROUP BY county_fips, year
      HAVING SUM(storm_damage) >= 1e6 AND SUM(disasters) > 0) cy
JOIN County c ON c.county_fips = cy.county_fips
GROUP BY area;

-- q11. do renters get approved as often as homeowners, and do they get the same amount?
SELECT tenure,
       SUM(valid_registrations)                                          AS applied,
       SUM(approved_count)                                               AS approved,
       ROUND(100 * SUM(approved_count) / SUM(valid_registrations), 1)    AS pct_approved,
       ROUND(SUM(total_approved_amount) / SUM(approved_count))           AS avg_aid_nominal_dollars,
       ROUND(SUM(approved_2024) / SUM(approved_count))                   AS avg_aid_2024_dollars
FROM v_household_aid
GROUP BY tenure;

-- q12. what does the public aid actually get spent on, and is it different for hurricanes, floods and severe storms?
SELECT dc.description AS category, dc.work_type,
       ROUND(100 * SUM(IF(p.hazard_group = 'Tropical', p.federal_share_2024, 0)) / MAX(t.tropical), 1) AS pct_hurricanes,
       ROUND(100 * SUM(IF(p.hazard_group = 'Flood', p.federal_share_2024, 0)) / MAX(t.flood), 1) AS pct_floods,
       ROUND(100 * SUM(IF(p.hazard_group = 'Severe Storm', p.federal_share_2024, 0)) / MAX(t.severe), 1) AS pct_severe_storms
FROM v_public_aid p
JOIN DamageCategory dc ON dc.category_code = p.category_code
CROSS JOIN (SELECT SUM(IF(hazard_group = 'Tropical',     federal_share_2024, 0)) AS tropical,
                   SUM(IF(hazard_group = 'Flood',        federal_share_2024, 0)) AS flood,
                   SUM(IF(hazard_group = 'Severe Storm', federal_share_2024, 0)) AS severe
            FROM v_public_aid) t
GROUP BY dc.category_code, dc.description, dc.work_type
ORDER BY pct_hurricanes DESC;

-- q13. show everything about one disaster using our stored procedure (1603 is hurricane katrina in louisiana)
CALL disaster_report(1603);
