-- Storm Damage and Disaster Aid Across U.S. Counties
-- Logical model (MySQL 8). Tables only; data is loaded later from data/processed/.
-- Counties use 5-digit FIPS codes (2-digit state + 3-digit county) everywhere.

DROP DATABASE IF EXISTS disaster_aid;
CREATE DATABASE disaster_aid;
USE disaster_aid;

-- ---------------------------------------------------------------- places

CREATE TABLE State (
    state_fips   CHAR(2)      PRIMARY KEY,
    state_abbr   CHAR(2)      NOT NULL UNIQUE,
    state_name   VARCHAR(50)  NOT NULL,
    fema_region  TINYINT      NOT NULL            -- FEMA regions 1-10
);

CREATE TABLE County (
    county_fips  CHAR(5)      PRIMARY KEY,
    state_fips   CHAR(2)      NOT NULL,
    county_name  VARCHAR(100) NOT NULL,
    rucc_code    TINYINT      NULL,               -- USDA rural-urban code, 1 (big metro) to 9 (most rural)
    is_rural     BOOLEAN      NULL,               -- rucc_code >= 4
    FOREIGN KEY (state_fips) REFERENCES State(state_fips)
);

-- One row per county per year (population, income, poverty)
CREATE TABLE CountyYear (
    county_fips           CHAR(5)       NOT NULL,
    year                  SMALLINT      NOT NULL,
    population            INT           NULL,
    median_household_inc  INT           NULL,
    poverty_rate          DECIMAL(4,1)  NULL,     -- percent
    PRIMARY KEY (county_fips, year),
    FOREIGN KEY (county_fips) REFERENCES County(county_fips)
);

-- ---------------------------------------------------------------- lookups

-- FEMA incident types (Hurricane, Flood, Severe Storm, ...)
CREATE TABLE IncidentType (
    incident_type  VARCHAR(30)  PRIMARY KEY,
    hazard_group   VARCHAR(20)  NOT NULL          -- Tropical, Flood, Severe Storm, Winter, Fire, ...
);

-- NOAA event types (56 labels), each mapped to one FEMA incident type
CREATE TABLE EventType (
    event_type     VARCHAR(30)  PRIMARY KEY,
    incident_type  VARCHAR(30)  NULL,             -- NULL if no FEMA equivalent (e.g. Rip Current)
    FOREIGN KEY (incident_type) REFERENCES IncidentType(incident_type)
);

-- Public Assistance work categories A-G (debris, roads, buildings, ...)
CREATE TABLE DamageCategory (
    category_code  CHAR(1)      PRIMARY KEY,
    description    VARCHAR(60)  NOT NULL,
    work_type      ENUM('Emergency', 'Permanent', 'Administrative') NOT NULL
);

-- Monthly inflation index, used to convert dollars to 2024 dollars
CREATE TABLE Cpi (
    year   SMALLINT      NOT NULL,
    month  TINYINT       NOT NULL,
    cpi_u  DECIMAL(7,3)  NOT NULL,
    PRIMARY KEY (year, month)
);

-- ---------------------------------------------------------------- storms (NOAA)

CREATE TABLE StormEvent (
    event_id         INT            PRIMARY KEY,  -- NOAA EVENT_ID
    episode_id       INT            NULL,         -- groups events from the same weather system
    event_type       VARCHAR(30)    NOT NULL,
    state_fips       CHAR(2)        NOT NULL,
    begin_date       DATETIME       NOT NULL,
    end_date         DATETIME       NOT NULL,
    damage_property  DECIMAL(15,2)  NULL,         -- dollars; NULL = not reported (not the same as 0)
    damage_crops     DECIMAL(15,2)  NULL,
    deaths           SMALLINT       NOT NULL DEFAULT 0,
    injuries         SMALLINT       NOT NULL DEFAULT 0,
    magnitude        DECIMAL(9,2)   NULL,         -- wind speed (knots) or hail size (inches)
    tor_f_scale      VARCHAR(4)     NULL,         -- tornado rating, e.g. EF3
    begin_lat        DECIMAL(7,4)   NULL,         -- where the event started (not all events have it)
    begin_lon        DECIMAL(8,4)   NULL,
    FOREIGN KEY (event_type) REFERENCES EventType(event_type),
    FOREIGN KEY (state_fips) REFERENCES State(state_fips),
    INDEX idx_storm_date (begin_date),
    INDEX idx_storm_type (event_type)
);

-- Counties a storm affected. County-based events get one row;
-- zone-based events (40% of NOAA) get one row per county in the zone.
CREATE TABLE StormEventCounty (
    event_id      INT      NOT NULL,
    county_fips   CHAR(5)  NOT NULL,
    damage_share  DECIMAL(15,2) NULL,             -- event damage split evenly across its counties
    PRIMARY KEY (event_id, county_fips),
    FOREIGN KEY (event_id)    REFERENCES StormEvent(event_id),
    FOREIGN KEY (county_fips) REFERENCES County(county_fips),
    INDEX idx_sec_county (county_fips)
);

-- ---------------------------------------------------------------- disasters and aid (FEMA)

CREATE TABLE Disaster (
    disaster_number   INT          PRIMARY KEY,
    state_fips        CHAR(2)      NOT NULL,
    declaration_type  ENUM('DR', 'EM', 'FM') NOT NULL,  -- major disaster / emergency / fire
    incident_type     VARCHAR(30)  NOT NULL,
    title             VARCHAR(120) NOT NULL,
    incident_begin    DATE         NOT NULL,
    incident_end      DATE         NULL,
    declaration_date  DATE         NOT NULL,
    ia_declared       BOOLEAN      NOT NULL,      -- individual (household) assistance
    pa_declared       BOOLEAN      NOT NULL,      -- public assistance
    hm_declared       BOOLEAN      NOT NULL,      -- hazard mitigation
    FOREIGN KEY (state_fips)    REFERENCES State(state_fips),
    FOREIGN KEY (incident_type) REFERENCES IncidentType(incident_type),
    INDEX idx_disaster_dates (incident_begin, incident_end)
);

-- Counties included in a declaration
CREATE TABLE DisasterCounty (
    disaster_number  INT      NOT NULL,
    county_fips      CHAR(5)  NOT NULL,
    PRIMARY KEY (disaster_number, county_fips),
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    INDEX idx_dc_county (county_fips)
);

-- Public Assistance: aid to local governments, one row per project
CREATE TABLE AidProject (
    project_id         INT            AUTO_INCREMENT PRIMARY KEY,
    disaster_number    INT            NOT NULL,
    pw_number          INT            NOT NULL,   -- project worksheet number
    applicant_id       VARCHAR(20)    NOT NULL,   -- city, county, school district, ...
    county_fips        CHAR(5)        NULL,       -- NULL for statewide projects
    category_code      CHAR(1)        NOT NULL,
    project_size       ENUM('Small', 'Large') NOT NULL,
    project_amount     DECIMAL(15,2)  NOT NULL,   -- estimated cost
    federal_share      DECIMAL(15,2)  NOT NULL,   -- federal share obligated
    first_obligated    DATE           NULL,
    UNIQUE (disaster_number, pw_number, applicant_id),
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    FOREIGN KEY (category_code)   REFERENCES DamageCategory(category_code),
    INDEX idx_aid_county (county_fips)
);

-- Individual Assistance: aid to households, by disaster, ZIP code and owner/renter
CREATE TABLE HouseholdAid (
    household_aid_id      INT            AUTO_INCREMENT PRIMARY KEY,
    disaster_number       INT            NOT NULL,
    county_fips           CHAR(5)        NULL,     -- matched from county name; NULL if unmatched
    zip_code              CHAR(5)        NOT NULL,
    tenure                ENUM('Owner', 'Renter') NOT NULL,
    valid_registrations   INT            NOT NULL, -- households that applied
    total_inspected       INT            NOT NULL,
    approved_count        INT            NOT NULL, -- households approved for aid
    total_approved_amount DECIMAL(15,2)  NOT NULL,
    repair_replace_amount DECIMAL(15,2)  NOT NULL,
    rental_amount         DECIMAL(15,2)  NOT NULL,
    other_needs_amount    DECIMAL(15,2)  NOT NULL,
    FOREIGN KEY (disaster_number) REFERENCES Disaster(disaster_number),
    FOREIGN KEY (county_fips)     REFERENCES County(county_fips),
    INDEX idx_ha_county (county_fips)
);

-- ---------------------------------------------------------------- the bridge

-- Storm events matched to the disaster declaration they likely caused:
-- same county, storm date inside the incident period, compatible type.
CREATE TABLE EventDisasterLink (
    event_id         INT      NOT NULL,
    disaster_number  INT      NOT NULL,
    county_fips      CHAR(5)  NOT NULL,
    PRIMARY KEY (event_id, disaster_number, county_fips),
    FOREIGN KEY (event_id, county_fips)        REFERENCES StormEventCounty(event_id, county_fips),
    FOREIGN KEY (disaster_number, county_fips) REFERENCES DisasterCounty(disaster_number, county_fips)
);
