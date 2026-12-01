-- Match each storm to the disaster declaration it most likely belongs to:
-- the storm hit a county named in the declaration, during the declared incident period,
-- and both are weather events (pandemics, earthquakes, etc. are skipped).
INSERT INTO EventDisasterLink (event_id, disaster_number, county_fips)
SELECT sec.event_id, dc.disaster_number, sec.county_fips
FROM StormEventCounty sec
JOIN StormEvent     se ON se.event_id = sec.event_id
JOIN EventType      et ON et.event_type = se.event_type
JOIN DisasterCounty dc ON dc.county_fips = sec.county_fips
JOIN Disaster       d  ON d.disaster_number = dc.disaster_number
JOIN IncidentType   it ON it.incident_type = d.incident_type
WHERE et.incident_type IS NOT NULL
  AND it.hazard_group NOT IN ('Non-weather', 'Geologic')
  AND se.begin_date >= d.incident_begin
  AND se.begin_date <  DATE_ADD(COALESCE(d.incident_end, d.incident_begin), INTERVAL 1 DAY);
