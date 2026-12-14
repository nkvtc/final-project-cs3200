-- step 1: makes the database and all the tables
-- the data gets loaded after this by scripts/load_database.py
-- every county uses the 5 digit fips code (2 for the state, 3 for the county)

DROP DATABASE IF EXISTS disaster_aid;
CREATE DATABASE disaster_aid;
USE disaster_aid;

-- places: states and counties

CREATE TABLE State (
    state_fips   CHAR(2)      PRIMARY KEY,
    state_abbr   CHAR(2)      NOT NULL UNIQUE,
    state_name   VARCHAR(50)  NOT NULL,
    fema_region  TINYINT      NOT NULL            -- fema splits the country into 10 regions
);

CREATE TABLE County (
    county_fips  CHAR(5)      PRIMARY KEY,
    state_fips   CHAR(2)      NOT NULL,
    county_name  VARCHAR(100) NOT NULL,
    rucc_code    TINYINT      NULL,               -- usda code, 1 is a big city and 9 is the most rural
    is_rural     BOOLEAN      NULL,               -- true if rucc_code is 4 or higher
    FOREIGN KEY (state_fips) REFERENCES State(state_fips)
);

-- census info, one row for each county each year
CREATE TABLE CountyYear (
    county_fips           CHAR(5)       NOT NULL,
    year                  SMALLINT      NOT NULL,
    population            INT           NULL,
    median_household_inc  INT           NULL,
    poverty_rate          DECIMAL(4,1)  NULL,     -- this is a percent
    PRIMARY KEY (county_fips, year),
    FOREIGN KEY (county_fips) REFERENCES County(county_fips)
);

-- lookup tables

-- what fema calls each type of disaster (hurricane, flood, severe storm...)
CREATE TABLE IncidentType (
    incident_type  VARCHAR(30)  PRIMARY KEY,
    hazard_group   VARCHAR(20)  NOT NULL          -- bigger groups we use for the charts
);

-- what noaa calls each type of storm (56 of them), matched to the fema type it goes with
CREATE TABLE EventType (
    event_type     VARCHAR(30)  PRIMARY KEY,
    incident_type  VARCHAR(30)  NULL,             -- NULL if fema doesn't have one, like rip currents
    FOREIGN KEY (incident_type) REFERENCES IncidentType(incident_type)
);

-- what the public aid money gets spent on (debris, roads, buildings...)
CREATE TABLE DamageCategory (
    category_code  CHAR(1)      PRIMARY KEY,
    description    VARCHAR(60)  NOT NULL,
    work_type      ENUM('Emergency', 'Permanent', 'Administrative') NOT NULL
);

-- inflation for each month, we use this to turn everything into 2024 dollars
CREATE TABLE Cpi (
    year   SMALLINT      NOT NULL,
    month  TINYINT       NOT NULL,
    cpi_u  DECIMAL(7,3)  NOT NULL,
    PRIMARY KEY (year, month)
);

-- storms from noaa

CREATE TABLE StormEvent (
    event_id         INT            PRIMARY KEY,  -- noaa's own id
    episode_id       INT            NULL,         -- same number means same weather system
    event_type       VARCHAR(30)    NOT NULL,
    state_fips       CHAR(2)        NOT NULL,
    begin_date       DATETIME       NOT NULL,
    end_date         DATETIME       NOT NULL,
    damage_property  DECIMAL(15,2)  NULL,         -- NULL means nobody reported it, not that it was $0
    damage_crops     DECIMAL(15,2)  NULL,
    deaths           SMALLINT       NOT NULL DEFAULT 0,
    injuries         SMALLINT       NOT NULL DEFAULT 0,
    magnitude        DECIMAL(9,2)   NULL,         -- wind speed in knots or hail size in inches
    tor_f_scale      VARCHAR(4)     NULL,         -- tornado rating like ef3
    begin_lat        DECIMAL(7,4)   NULL,         -- where it started, some storms don't have this
    begin_lon        DECIMAL(8,4)   NULL,
    FOREIGN KEY (event_type) REFERENCES EventType(event_type),
    FOREIGN KEY (state_fips) REFERENCES State(state_fips),
    INDEX idx_storm_date (begin_date),
    INDEX idx_storm_type (event_type)
);

-- which counties each storm hit
-- about 40% of noaa storms are for a weather zone, so those get a row for every county in the zone
CREATE TABLE StormEventCounty (
    event_id      INT      NOT NULL,
    county_fips   CHAR(5)  NOT NULL,
    damage_share  DECIMAL(15,2) NULL,             -- storm's damage split evenly between its counties
    PRIMARY KEY (event_id, county_fips),
    FOREIGN KEY (event_id)    REFERENCES StormEvent(event_id),
    FOREIGN KEY (county_fips) REFERENCES County(county_fips),
    INDEX idx_sec_county (county_fips)
);

-- disasters and aid from fema

CREATE TABLE Disaster (
    disaster_number   INT          PRIMARY KEY,
    state_fips        CHAR(2)      NOT NULL,
    declaration_type  ENUM('DR', 'EM', 'FM') NOT NULL,  -- major disaster, emergency, fire
    incident_type     VARCHAR(30)  NOT NULL,
    title             VARCHAR(120) NOT NULL,
    incident_begin    DATE         NOT NULL,
    incident_end      DATE         NULL,
    declaration_date  DATE         NOT NULL,
    ia_declared       BOOLEAN      NOT NULL,      -- aid for households
    pa_declared       BOOLEAN      NOT NULL,      -- aid for local governments
    hm_declared       BOOLEAN      NOT NULL,      -- money to prevent future damage
    FOREIGN KEY (state_fips)    REFERENCES State(state_fips),
    FOREIGN KEY (incident_type) REFERENCES IncidentType(incident_type),
    INDEX idx_disaster_dates (incident_begin, incident_end)
);

-- which counties were part of each declaration
CREATE TABLE DisasterCounty (
    disaster_number  INT      NOT NULL,
    county_fips      CHAR(5)  NOT NULL,
    PRIMARY KEY (disaster_number, county_fips),
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    INDEX idx_dc_county (county_fips)
);

-- aid that went to local governments, one row per project
CREATE TABLE AidProject (
    project_id         INT            AUTO_INCREMENT PRIMARY KEY,
    disaster_number    INT            NOT NULL,
    pw_number          INT            NOT NULL,   -- fema's project number
    applicant_id       VARCHAR(20)    NOT NULL,   -- city, county, school district, etc
    county_fips        CHAR(5)        NULL,       -- NULL if the project was for the whole state
    category_code      CHAR(1)        NOT NULL,
    project_size       ENUM('Small', 'Large') NOT NULL,
    project_amount     DECIMAL(15,2)  NOT NULL,   -- estimated cost of the project
    federal_share      DECIMAL(15,2)  NOT NULL,   -- the part the federal government paid
    first_obligated    DATE           NULL,
    UNIQUE (disaster_number, pw_number, applicant_id),
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    FOREIGN KEY (category_code)   REFERENCES DamageCategory(category_code),
    INDEX idx_aid_county (county_fips)
);

-- aid that went to households, one row per disaster, zip code and owner or renter
CREATE TABLE HouseholdAid (
    household_aid_id      INT            AUTO_INCREMENT PRIMARY KEY,
    disaster_number       INT            NOT NULL,
    county_fips           CHAR(5)        NULL,     -- matched by county name, NULL if we couldn't match it
    zip_code              CHAR(5)        NOT NULL,
    tenure                ENUM('Owner', 'Renter') NOT NULL,
    valid_registrations   INT            NOT NULL, -- how many applied
    total_inspected       INT            NOT NULL,
    approved_count        INT            NOT NULL, -- how many got approved
    total_approved_amount DECIMAL(15,2)  NOT NULL,
    repair_replace_amount DECIMAL(15,2)  NOT NULL,
    rental_amount         DECIMAL(15,2)  NOT NULL,
    other_needs_amount    DECIMAL(15,2)  NOT NULL,
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    INDEX idx_ha_county (county_fips)
);

-- connects storms to disasters, this gets filled in by 2_link_storms.sql
-- both foreign keys share county_fips, so a link only works if the storm hit that county
-- and the county was actually in the declaration
CREATE TABLE EventDisasterLink (
    event_id         INT      NOT NULL,
    disaster_number  INT      NOT NULL,
    county_fips      CHAR(5)  NOT NULL,
    PRIMARY KEY (event_id, disaster_number, county_fips),
    FOREIGN KEY (event_id, county_fips)        REFERENCES StormEventCounty(event_id, county_fips),
    FOREIGN KEY (disaster_number, county_fips) REFERENCES DisasterCounty(disaster_number, county_fips)
);
