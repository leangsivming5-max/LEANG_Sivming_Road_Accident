-- Road Accident warehouse: star schema (PostgreSQL). Run inside the road_dw database.
-- No names, phones or plate numbers are stored here: personal data stays in road_oltp.

-- ---------- Dimensions ----------
CREATE TABLE IF NOT EXISTS dim_date (
    date_key      INT PRIMARY KEY,              -- YYYYMMDD, e.g. 20261211
    full_date     DATE NOT NULL UNIQUE,
    year          INT NOT NULL,
    quarter       INT NOT NULL,
    month         INT NOT NULL,
    month_name    VARCHAR(10) NOT NULL,
    day_of_week   INT NOT NULL,                 -- 1 = Monday ... 7 = Sunday
    day_name      VARCHAR(10) NOT NULL,
    is_weekend    BOOLEAN NOT NULL,
    holiday_name  VARCHAR(30),                  -- NULL on ordinary days
    season        VARCHAR(10) NOT NULL          -- WET (May-Oct) or DRY
);

CREATE TABLE IF NOT EXISTS dim_time_of_day (
    time_key         INT PRIMARY KEY,           -- the hour, 0-23
    hour             INT NOT NULL,
    period           VARCHAR(10) NOT NULL,      -- MORNING, AFTERNOON, EVENING, NIGHT
    light_condition  VARCHAR(10) NOT NULL       -- DAY or NIGHT
);

CREATE TABLE IF NOT EXISTS dim_location (
    location_key   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    district_id    INT NOT NULL UNIQUE,         -- business key from road_oltp
    district_name  VARCHAR(100) NOT NULL,
    province_name  VARCHAR(100) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_road (
    road_key   INT PRIMARY KEY,                 -- 0 = unknown road
    road_id    INT UNIQUE,                      -- business key from road_oltp
    road_code  VARCHAR(30) NOT NULL,
    road_type  VARCHAR(20) NOT NULL
);

CREATE TABLE IF NOT EXISTS dim_conditions (     -- junk dimension: cause x weather
    conditions_key  INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    main_cause      VARCHAR(30) NOT NULL,
    weather         VARCHAR(20) NOT NULL,
    UNIQUE (main_cause, weather)
);

CREATE TABLE IF NOT EXISTS dim_victim_profile (
    profile_key     INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    age_group       VARCHAR(10) NOT NULL,
    sex             VARCHAR(10) NOT NULL,
    road_user_role  VARCHAR(20) NOT NULL,
    vehicle_type    VARCHAR(20) NOT NULL,
    helmet_status   VARCHAR(20) NOT NULL,       -- WORN, NOT_WORN, NOT_APPLICABLE
    severity        VARCHAR(10) NOT NULL,
    UNIQUE (age_group, sex, road_user_role, vehicle_type, helmet_status, severity)
);

-- ---------- Facts ----------
CREATE TABLE IF NOT EXISTS fact_accident (      -- grain: one accident
    accident_id      BIGINT PRIMARY KEY,
    date_key         INT NOT NULL REFERENCES dim_date(date_key),
    time_key         INT NOT NULL REFERENCES dim_time_of_day(time_key),
    location_key     INT NOT NULL REFERENCES dim_location(location_key),
    road_key         INT NOT NULL REFERENCES dim_road(road_key),
    conditions_key   INT NOT NULL REFERENCES dim_conditions(conditions_key),
    vehicle_count    INT NOT NULL,
    victim_count     INT NOT NULL,
    death_count      INT NOT NULL,
    serious_count    INT NOT NULL,
    minor_count      INT NOT NULL,
    motorbike_count  INT NOT NULL
);

CREATE TABLE IF NOT EXISTS fact_victim (        -- grain: one victim
    victim_id         BIGINT PRIMARY KEY,
    accident_id       BIGINT NOT NULL REFERENCES fact_accident(accident_id),
    date_key          INT NOT NULL REFERENCES dim_date(date_key),
    location_key      INT NOT NULL REFERENCES dim_location(location_key),
    conditions_key    INT NOT NULL REFERENCES dim_conditions(conditions_key),
    profile_key       INT NOT NULL REFERENCES dim_victim_profile(profile_key),
    is_fatal          INT NOT NULL CHECK (is_fatal IN (0, 1)),
    went_to_hospital  INT NOT NULL CHECK (went_to_hospital IN (0, 1))
);

CREATE INDEX IF NOT EXISTS ix_fact_accident_date     ON fact_accident(date_key);
CREATE INDEX IF NOT EXISTS ix_fact_accident_location ON fact_accident(location_key);
CREATE INDEX IF NOT EXISTS ix_fact_victim_profile    ON fact_victim(profile_key);

-- ---------- ETL audit: one row per run ----------
CREATE TABLE IF NOT EXISTS etl_audit (
    run_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    started_at    TIMESTAMPTZ NOT NULL,
    finished_at   TIMESTAMPTZ,
    accidents     INT,
    victims       INT,
    status        VARCHAR(10) NOT NULL,         -- SUCCESS or FAILED
    message       TEXT
);

-- ---------- Fixed dimension rows ----------
INSERT INTO dim_time_of_day(time_key, hour, period, light_condition)
SELECT h, h,
       CASE WHEN h BETWEEN 6 AND 11 THEN 'MORNING'
            WHEN h BETWEEN 12 AND 17 THEN 'AFTERNOON'
            WHEN h BETWEEN 18 AND 21 THEN 'EVENING'
            ELSE 'NIGHT' END,
       CASE WHEN h BETWEEN 6 AND 17 THEN 'DAY' ELSE 'NIGHT' END
FROM generate_series(0, 23) AS h
ON CONFLICT (time_key) DO NOTHING;

INSERT INTO dim_road(road_key, road_id, road_code, road_type)
VALUES (0, NULL, 'UNKNOWN', 'UNKNOWN')
ON CONFLICT (road_key) DO NOTHING;

INSERT INTO dim_conditions(main_cause, weather)
SELECT c, w
FROM unnest(ARRAY['SPEEDING','DRUNK_DRIVING','OVERTAKING','NO_RIGHT_OF_WAY','ROAD_CONDITION','OTHER']) AS c,
     unnest(ARRAY['CLEAR','RAIN','FOG']) AS w
ON CONFLICT (main_cause, weather) DO NOTHING;

-- ---------- Views for easy analysis ----------
CREATE OR REPLACE VIEW v_accidents AS
SELECT f.*, d.full_date, d.year, d.month, d.month_name, d.day_name, d.is_weekend, d.holiday_name, d.season,
       t.hour, t.period, t.light_condition, l.district_name, l.province_name,
       r.road_code, r.road_type, c.main_cause, c.weather
FROM fact_accident f
JOIN dim_date d USING (date_key)
JOIN dim_time_of_day t USING (time_key)
JOIN dim_location l USING (location_key)
JOIN dim_road r USING (road_key)
JOIN dim_conditions c USING (conditions_key);

CREATE OR REPLACE VIEW v_victims AS
SELECT f.*, d.full_date, d.year, d.month, d.season, l.district_name, l.province_name,
       c.main_cause, c.weather, p.age_group, p.sex, p.road_user_role, p.vehicle_type, p.helmet_status, p.severity
FROM fact_victim f
JOIN dim_date d USING (date_key)
JOIN dim_location l USING (location_key)
JOIN dim_conditions c USING (conditions_key)
JOIN dim_victim_profile p USING (profile_key);
