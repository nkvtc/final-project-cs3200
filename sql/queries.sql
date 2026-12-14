-- step 6: the queries for our report, run everything else first
-- all the money is in 2024 dollars
-- damage is property damage from noaa, aid is fema public assistance plus aid to households
-- we leave out earthquakes and anything that isn't weather, like covid
USE disaster_aid;

-- q1. when one type of storm does over $100 million in damage to a county, how often does that county get declared?
-- we go by whichever storm type did at least 80% of the damage that year
-- it counts as declared if the county was in any weather declaration that year
WITH storms AS (
    SELECT hazard_group, storm_damage,
        SUM(storm_damage) OVER (PARTITION BY county_fips, year) AS total,
        SUM(disasters) OVER (PARTITION BY county_fips, year) AS declarations
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
)
SELECT hazard_group AS storm_type,
    COUNT(*) AS times_hit,
    ROUND(100 * AVG(declarations > 0)) AS pct_declared,
    ROUND(SUM(IF(declarations = 0, total, 0)) / 1e9, 1) AS undeclared_billions
FROM storms
WHERE total >= 100000000 AND storm_damage >= 0.8 * total
AND hazard_group IN ('Tropical', 'Flood', 'Severe Storm', 'Tornado', 'Fire', 'Winter')
GROUP BY hazard_group
ORDER BY pct_declared DESC;

-- q2. which states have the most damage that never got a declaration? (only states with over $5 billion in damage)
WITH totals AS (
    SELECT county_fips, year, SUM(storm_damage) AS damage, SUM(disasters) AS declarations
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
)
SELECT s.state_name,
    ROUND(SUM(t.damage) / 1e9, 1) AS damage_billions,
    ROUND(SUM(IF(t.declarations = 0, t.damage, 0)) / 1e9, 1) AS undeclared_billions,
    ROUND(100 * SUM(IF(t.declarations = 0, t.damage, 0)) / SUM(t.damage)) AS pct_undeclared
FROM totals t
JOIN County c ON c.county_fips = t.county_fips
JOIN State s ON s.state_fips = c.state_fips
GROUP BY s.state_name
HAVING SUM(t.damage) > 5000000000
ORDER BY SUM(IF(t.declarations = 0, t.damage, 0)) / SUM(t.damage) DESC
LIMIT 10;

-- q3. what were the biggest losses that got no declaration at all, and what was the worst storm in each one?
WITH undeclared AS (
    SELECT county_fips, year, SUM(storm_damage) AS damage
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
    HAVING SUM(disasters) = 0
    ORDER BY damage DESC LIMIT 8
)
SELECT c.county_name, s.state_abbr, u.year,
    ROUND(u.damage / 1e9, 2) AS damage_billions,
    worst.event_type AS worst_storm, DATE(worst.begin_date) AS storm_date,
    ROUND(worst.damage_2024 / 1e9, 2) AS storm_billions
FROM undeclared u
JOIN County c ON c.county_fips = u.county_fips
JOIN State s ON s.state_fips = c.state_fips
JOIN LATERAL (
    SELECT event_type, begin_date, damage_2024
    FROM v_storm_damage v
    WHERE v.county_fips = u.county_fips AND v.year = u.year
    ORDER BY damage_2024 DESC LIMIT 1
) worst
ORDER BY u.damage DESC;

-- q4. how much of the aid goes to just the biggest disasters? (top 1%, 5%, 10% and 50%)
WITH ranked AS (
    SELECT hazard_group, public_aid_2024 + household_aid_2024 AS aid,
        ROW_NUMBER() OVER (ORDER BY public_aid_2024 + household_aid_2024 DESC) AS place,
        COUNT(*) OVER () AS num_disasters,
        SUM(public_aid_2024 + household_aid_2024) OVER () AS total_aid
    FROM v_disaster_summary
    WHERE declaration_type = 'DR' AND hazard_group NOT IN ('Non-weather', 'Geologic')
    AND public_aid_2024 + household_aid_2024 > 0
)
SELECT p.pct AS top_pct,
    COUNT(*) AS disasters,
    SUM(hazard_group = 'Tropical') AS hurricanes,
    ROUND(SUM(aid) / 1e9, 1) AS aid_billions,
    ROUND(100 * SUM(aid) / MAX(total_aid)) AS pct_of_all_aid
FROM ranked
JOIN (SELECT 1 AS pct UNION SELECT 5 UNION SELECT 10 UNION SELECT 50 UNION SELECT 100) p
    ON place <= FLOOR(num_disasters * p.pct / 100)
GROUP BY p.pct
ORDER BY p.pct;

-- q5. the top 1% is 14 disasters, so how much of the damage did those 14 actually cause?
-- some storms match more than one of the 14, so we only count each storm once
WITH top14 AS (
    SELECT disaster_number, public_aid_2024 + household_aid_2024 AS aid
    FROM v_disaster_summary
    WHERE declaration_type = 'DR' AND hazard_group NOT IN ('Non-weather', 'Geologic')
    ORDER BY aid DESC LIMIT 14
),
top_storms AS (
    SELECT DISTINCT l.event_id, l.county_fips
    FROM EventDisasterLink l
    JOIN top14 t ON t.disaster_number = l.disaster_number
),
totals AS (
    SELECT
        (SELECT SUM(aid) FROM top14) AS top_aid,
        (SELECT SUM(public_aid_2024 + household_aid_2024) FROM v_disaster_summary
         WHERE declaration_type = 'DR' AND hazard_group NOT IN ('Non-weather', 'Geologic')) AS all_aid,
        (SELECT SUM(v.damage_2024) FROM top_storms t
         JOIN v_storm_damage v ON v.event_id = t.event_id AND v.county_fips = t.county_fips) AS top_damage,
        (SELECT SUM(storm_damage) FROM CountyHazardYear
         WHERE hazard_group NOT IN ('Non-weather', 'Geologic')) AS all_damage
)
SELECT 'Top 14 disasters' AS disasters,
    ROUND(top_aid / 1e9) AS aid_billions,
    ROUND(100 * top_aid / all_aid) AS pct_of_aid,
    ROUND(top_damage / 1e9) AS damage_billions,
    ROUND(100 * top_damage / all_damage) AS pct_of_damage,
    ROUND(top_aid / top_damage, 2) AS aid_per_dollar
FROM totals
UNION ALL
SELECT 'Everything else',
    ROUND((all_aid - top_aid) / 1e9),
    ROUND(100 * (all_aid - top_aid) / all_aid),
    ROUND((all_damage - top_damage) / 1e9),
    ROUND(100 * (all_damage - top_damage) / all_damage),
    ROUND((all_aid - top_aid) / (all_damage - top_damage), 2)
FROM totals;

-- q6. which big disasters (over $1 billion in damage) got the least aid for how much damage they did?
WITH damage AS (
    SELECT l.disaster_number, COUNT(DISTINCT l.event_id) AS storms, SUM(v.damage_2024) AS total
    FROM EventDisasterLink l
    JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
    GROUP BY l.disaster_number
)
SELECT s.disaster_number, s.title, s.state_abbr AS state, YEAR(s.incident_begin) AS year, d.storms,
    ROUND(d.total / 1e9, 2) AS damage_billions,
    ROUND((s.public_aid_2024 + s.household_aid_2024) / 1e6, 1) AS aid_millions,
    ROUND(100 * (s.public_aid_2024 + s.household_aid_2024) / d.total, 1) AS cents_per_dollar
FROM damage d
JOIN v_disaster_summary s ON s.disaster_number = d.disaster_number
WHERE s.declaration_type = 'DR' AND d.total >= 1000000000 AND YEAR(s.incident_begin) >= 1999
ORDER BY (s.public_aid_2024 + s.household_aid_2024) / d.total
LIMIT 8;

-- q7. what's the median aid per dollar of damage for each type of disaster?
-- mysql doesn't have a median function, so we number the rows and take the middle one (or the middle two)
WITH damage AS (
    SELECT l.disaster_number, SUM(v.damage_2024) AS total
    FROM EventDisasterLink l
    JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
    GROUP BY l.disaster_number
),
ratios AS (
    SELECT s.hazard_group, (s.public_aid_2024 + s.household_aid_2024) / d.total AS ratio
    FROM v_disaster_summary s
    JOIN damage d ON d.disaster_number = s.disaster_number
    WHERE s.declaration_type = 'DR' AND d.total >= 1000000000 AND YEAR(s.incident_begin) >= 1999
),
numbered AS (
    SELECT hazard_group, ratio,
        ROW_NUMBER() OVER (PARTITION BY hazard_group ORDER BY ratio) AS row_num,
        COUNT(*) OVER (PARTITION BY hazard_group) AS num
    FROM ratios
)
SELECT hazard_group, MAX(num) AS big_disasters, ROUND(100 * AVG(ratio), 1) AS median_cents_per_dollar
FROM numbered
WHERE row_num IN (FLOOR((num + 1) / 2), CEIL((num + 1) / 2))
GROUP BY hazard_group
ORDER BY median_cents_per_dollar DESC;

-- q8. are disasters taking longer to get declared than they used to?
-- mysql doesn't have a median function, so we number the rows and take the middle one
WITH waits AS (
    SELECT DATEDIFF(d.declaration_date, d.incident_begin) AS days,
        CASE WHEN YEAR(d.incident_begin) <= 2004 THEN '1998-2004'
            WHEN YEAR(d.incident_begin) <= 2009 THEN '2005-2009'
            WHEN YEAR(d.incident_begin) <= 2014 THEN '2010-2014'
            WHEN YEAR(d.incident_begin) <= 2019 THEN '2015-2019'
            ELSE '2020-2024' END AS period
    FROM Disaster d
    JOIN IncidentType i ON i.incident_type = d.incident_type
    WHERE d.declaration_type = 'DR' AND i.hazard_group NOT IN ('Non-weather', 'Geologic')
    AND YEAR(d.incident_begin) BETWEEN 1998 AND 2024
    AND d.declaration_date >= d.incident_begin
),
numbered AS (
    SELECT period, days,
        ROW_NUMBER() OVER (PARTITION BY period ORDER BY days) AS row_num,
        COUNT(*) OVER (PARTITION BY period) AS num
    FROM waits
)
SELECT period, MAX(num) AS major_disasters, ROUND(AVG(days)) AS median_days
FROM numbered
WHERE row_num IN (FLOOR((num + 1) / 2), CEIL((num + 1) / 2))
GROUP BY period
ORDER BY period;

-- q9. if two counties have about the same damage, does the poorer one get declared less often?
-- we split the counties into 5 income groups each year, 1 is the lowest
WITH totals AS (
    SELECT county_fips, year, SUM(storm_damage) AS damage, SUM(disasters) AS declarations
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
    HAVING SUM(storm_damage) >= 1000000
),
income AS (
    SELECT t.damage, t.declarations,
        NTILE(5) OVER (PARTITION BY t.year ORDER BY y.median_household_inc) AS income_group
    FROM totals t
    JOIN CountyYear y ON y.county_fips = t.county_fips AND y.year = t.year
    WHERE y.median_household_inc IS NOT NULL
)
SELECT income_group,
    ROUND(100 * AVG(CASE WHEN damage < 10000000 THEN declarations > 0 END)) AS pct_1_to_10M,
    ROUND(100 * AVG(CASE WHEN damage >= 10000000 AND damage < 100000000 THEN declarations > 0 END)) AS pct_10_to_100M,
    ROUND(100 * AVG(CASE WHEN damage >= 100000000 THEN declarations > 0 END)) AS pct_over_100M
FROM income
GROUP BY income_group
ORDER BY income_group;

-- q10. once a county is declared, do rural counties get as much aid per dollar of damage as metro ones?
SELECT IF(c.is_rural = 1, 'Rural', 'Metro') AS area,
    COUNT(*) AS times_declared,
    ROUND(SUM(t.damage) / 1e9, 1) AS damage_billions,
    ROUND(SUM(t.aid) / 1e9, 1) AS aid_billions,
    ROUND(SUM(t.aid) / SUM(t.damage), 2) AS aid_per_dollar
FROM (
    SELECT county_fips, year, SUM(storm_damage) AS damage, SUM(public_aid + household_aid) AS aid
    FROM CountyHazardYear
    WHERE hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY county_fips, year
    HAVING SUM(storm_damage) >= 1000000 AND SUM(disasters) > 0
) t
JOIN County c ON c.county_fips = t.county_fips
GROUP BY area;

-- q11. do renters get approved as often as homeowners, and do they get the same amount?
SELECT tenure,
    SUM(valid_registrations) AS applied,
    SUM(approved_count) AS approved,
    ROUND(100 * SUM(approved_count) / SUM(valid_registrations), 1) AS pct_approved,
    ROUND(SUM(total_approved_amount) / SUM(approved_count)) AS avg_aid,
    ROUND(SUM(approved_2024) / SUM(approved_count)) AS avg_aid_2024
FROM v_household_aid
GROUP BY tenure;

-- q12. what does the public aid actually get spent on, and is it different for hurricanes, floods and severe storms?
WITH totals AS (
    SELECT hazard_group, SUM(federal_share_2024) AS total
    FROM v_public_aid
    GROUP BY hazard_group
)
SELECT d.description AS category, d.work_type,
    ROUND(SUM(IF(p.hazard_group = 'Tropical', 100 * p.federal_share_2024 / t.total, 0)), 1) AS pct_hurricanes,
    ROUND(SUM(IF(p.hazard_group = 'Flood', 100 * p.federal_share_2024 / t.total, 0)), 1) AS pct_floods,
    ROUND(SUM(IF(p.hazard_group = 'Severe Storm', 100 * p.federal_share_2024 / t.total, 0)), 1) AS pct_severe_storms
FROM v_public_aid p
JOIN DamageCategory d ON d.category_code = p.category_code
JOIN totals t ON t.hazard_group = p.hazard_group
GROUP BY d.description, d.work_type
ORDER BY pct_hurricanes DESC;

-- q13. show everything about one disaster using our stored procedure (1603 is hurricane katrina in louisiana)
CALL disaster_report(1603);
