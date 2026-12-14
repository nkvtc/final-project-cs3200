-- step 5: one stored function and two stored procedures
-- run this after the views and the summary table
USE disaster_aid;

DROP FUNCTION IF EXISTS to_2024_dollars;
DROP PROCEDURE IF EXISTS disaster_report;
DROP PROCEDURE IF EXISTS county_history;

DELIMITER //

-- turns an amount from any date into 2024 dollars
CREATE FUNCTION to_2024_dollars(amount DECIMAL(18,2), from_date DATE)
RETURNS DECIMAL(18,2)
READS SQL DATA
BEGIN
    DECLARE inflation DECIMAL(12,6);
    SELECT factor INTO inflation FROM v_cpi_factor
    WHERE year = YEAR(from_date) AND month = MONTH(from_date);
    RETURN ROUND(amount * inflation, 2);
END //

-- shows everything about one disaster: the summary, the 5 counties that got the most aid,
-- and what the money was spent on
-- example: CALL disaster_report(1603) is katrina in louisiana
CREATE PROCEDURE disaster_report(IN num INT)
BEGIN
    DECLARE storms INT;
    DECLARE damage DECIMAL(18,2);

    -- give an error if the disaster number isn't real
    IF NOT EXISTS (SELECT * FROM Disaster WHERE disaster_number = num) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'No disaster with that FEMA number';
    END IF;

    -- add up the storms we matched to it
    SELECT COUNT(DISTINCT l.event_id), SUM(v.damage_2024) INTO storms, damage
    FROM EventDisasterLink l
    JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
    WHERE l.disaster_number = num;

    -- summary
    SELECT title, state_abbr, incident_begin, days_to_declare, counties, storms AS storm_reports,
        ROUND(damage / 1e6, 1) AS damage_millions,
        ROUND((public_aid_2024 + household_aid_2024) / 1e6, 1) AS aid_millions
    FROM v_disaster_summary
    WHERE disaster_number = num;

    -- top 5 counties, adding both kinds of aid together
    SELECT c.county_name, ROUND(SUM(a.aid) / 1e6, 1) AS aid_millions
    FROM (
        SELECT county_fips, federal_share_2024 AS aid FROM v_public_aid WHERE disaster_number = num
        UNION ALL
        SELECT county_fips, approved_2024 FROM v_household_aid WHERE disaster_number = num
    ) a
    JOIN County c ON c.county_fips = a.county_fips
    GROUP BY c.county_fips, c.county_name
    ORDER BY SUM(a.aid) DESC
    LIMIT 5;

    -- what the money was spent on
    SELECT d.description, d.work_type, ROUND(SUM(p.federal_share_2024) / 1e6, 1) AS aid_millions
    FROM v_public_aid p
    JOIN DamageCategory d ON d.category_code = p.category_code
    WHERE p.disaster_number = num
    GROUP BY d.description, d.work_type
    ORDER BY SUM(p.federal_share_2024) DESC;
END //

-- shows one county year by year
-- example: CALL county_history('22071') is new orleans
CREATE PROCEDURE county_history(IN fips CHAR(5))
BEGIN
    SELECT year, SUM(storm_events) AS storm_reports,
        ROUND(SUM(storm_damage) / 1e6, 1) AS damage_millions,
        SUM(disasters) AS declarations,
        ROUND(SUM(public_aid + household_aid) / 1e6, 1) AS aid_millions
    FROM CountyHazardYear
    WHERE county_fips = fips AND hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY year
    ORDER BY year;
END //

DELIMITER ;
