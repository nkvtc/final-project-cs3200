-- step 5: one stored function and two stored procedures
-- run this after the views and the summary table
USE disaster_aid;

DROP FUNCTION IF EXISTS to_2024_dollars;
DROP PROCEDURE IF EXISTS disaster_report;
DROP PROCEDURE IF EXISTS county_history;

DELIMITER //

-- turns an amount from any date into 2024 dollars
CREATE FUNCTION to_2024_dollars(p_amount DECIMAL(18,2), p_date DATE)
RETURNS DECIMAL(18,2)
READS SQL DATA
BEGIN
    DECLARE v_factor DECIMAL(12,6);
    SELECT factor INTO v_factor
    FROM v_cpi_factor
    WHERE year = YEAR(p_date) AND month = MONTH(p_date);
    RETURN ROUND(p_amount * v_factor, 2);
END //

-- shows everything about one disaster: the summary, the 5 counties that got the most aid,
-- and what the money was spent on
-- example: CALL disaster_report(1603) is katrina in louisiana
CREATE PROCEDURE disaster_report(IN p_disaster INT)
BEGIN
    -- give an error if the disaster number isn't real
    IF NOT EXISTS (SELECT 1 FROM Disaster WHERE disaster_number = p_disaster) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'No disaster with that FEMA number';
    END IF;

    -- summary
    SELECT s.title, s.state_abbr, s.incident_begin, s.days_to_declare, s.counties,
           (SELECT COUNT(DISTINCT event_id) FROM EventDisasterLink WHERE disaster_number = p_disaster) AS storm_reports,
           ROUND((SELECT SUM(v.damage_2024)
                  FROM EventDisasterLink l
                  JOIN v_storm_damage v ON v.event_id = l.event_id AND v.county_fips = l.county_fips
                  WHERE l.disaster_number = p_disaster) / 1e6, 1) AS storm_damage_millions,
           ROUND((s.public_aid_2024 + s.household_aid_2024) / 1e6, 1) AS aid_millions
    FROM v_disaster_summary s
    WHERE s.disaster_number = p_disaster;

    -- top 5 counties, adding both kinds of aid together
    SELECT c.county_name, ROUND(SUM(a.amount) / 1e6, 1) AS aid_millions
    FROM (SELECT county_fips, federal_share_2024 AS amount FROM v_public_aid    WHERE disaster_number = p_disaster
          UNION ALL
          SELECT county_fips, approved_2024             FROM v_household_aid WHERE disaster_number = p_disaster) a
    JOIN County c ON c.county_fips = a.county_fips
    GROUP BY c.county_fips, c.county_name
    ORDER BY SUM(a.amount) DESC
    LIMIT 5;

    -- what the money was spent on
    SELECT dc.description, dc.work_type, ROUND(SUM(p.federal_share_2024) / 1e6, 1) AS aid_millions
    FROM v_public_aid p
    JOIN DamageCategory dc ON dc.category_code = p.category_code
    WHERE p.disaster_number = p_disaster
    GROUP BY dc.category_code, dc.description, dc.work_type
    ORDER BY SUM(p.federal_share_2024) DESC;
END //

-- shows one county year by year
-- example: CALL county_history('22071') is new orleans
CREATE PROCEDURE county_history(IN p_county CHAR(5))
BEGIN
    SELECT t.year,
           SUM(t.storm_events)                                 AS storm_reports,
           ROUND(SUM(t.storm_damage) / 1e6, 1)                 AS damage_millions,
           SUM(t.disasters)                                    AS declarations,
           ROUND(SUM(t.public_aid + t.household_aid) / 1e6, 1) AS aid_millions
    FROM CountyHazardYear t
    WHERE t.county_fips = p_county AND t.hazard_group NOT IN ('Non-weather', 'Geologic')
    GROUP BY t.year
    ORDER BY t.year;
END //

DELIMITER ;
