-- Road Accident Real-Time Reporting System: OLTP schema (PostgreSQL)
-- Run inside the road_oltp database.

-- ---------- Location ----------
CREATE TABLE IF NOT EXISTS provinces (
    province_id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name          VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS districts (
    district_id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    province_id   INT NOT NULL REFERENCES provinces(province_id),
    name          VARCHAR(100) NOT NULL,
    UNIQUE (province_id, name)
);

CREATE TABLE IF NOT EXISTS roads (
    road_id       INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    road_code     VARCHAR(30) NOT NULL UNIQUE,
    road_type     VARCHAR(20) NOT NULL
        CHECK (road_type IN ('NATIONAL', 'PROVINCIAL', 'CITY'))
);

-- ---------- People who report ----------
CREATE TABLE IF NOT EXISTS reporters (
    reporter_id   INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    full_name     VARCHAR(150) NOT NULL,
    phone         VARCHAR(30) NOT NULL,
    reporter_type VARCHAR(20) NOT NULL
        CHECK (reporter_type IN ('POLICE', 'AMBULANCE', 'CITIZEN'))
);

-- ---------- Hospitals ----------
CREATE TABLE IF NOT EXISTS hospitals (
    hospital_id     INT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name            VARCHAR(150) NOT NULL UNIQUE,
    district_id     INT NOT NULL REFERENCES districts(district_id),
    emergency_beds  INT NOT NULL CHECK (emergency_beds >= 0)
);

-- ---------- The accident (main record) ----------
CREATE TABLE IF NOT EXISTS accidents (
    accident_id      BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    occurred_at      TIMESTAMPTZ NOT NULL,
    district_id      INT NOT NULL REFERENCES districts(district_id),
    road_id          INT REFERENCES roads(road_id),
    latitude         NUMERIC(9,6) CHECK (latitude BETWEEN 9 AND 15),
    longitude        NUMERIC(9,6) CHECK (longitude BETWEEN 102 AND 108),
    main_cause       VARCHAR(30) NOT NULL
        CHECK (main_cause IN ('SPEEDING', 'DRUNK_DRIVING', 'OVERTAKING',
                              'NO_RIGHT_OF_WAY', 'ROAD_CONDITION', 'OTHER')),
    weather          VARCHAR(20) NOT NULL DEFAULT 'CLEAR'
        CHECK (weather IN ('CLEAR', 'RAIN', 'FOG')),
    light_condition  VARCHAR(10) NOT NULL
        CHECK (light_condition IN ('DAY', 'NIGHT')),
    status           VARCHAR(20) NOT NULL DEFAULT 'REPORTED'
        CHECK (status IN ('REPORTED', 'CONFIRMED', 'CLOSED')),
    reporter_id      INT NOT NULL REFERENCES reporters(reporter_id),
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (occurred_at <= created_at)
);

CREATE TABLE IF NOT EXISTS vehicles (
    vehicle_id    BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    accident_id   BIGINT NOT NULL REFERENCES accidents(accident_id) ON DELETE CASCADE,
    vehicle_type  VARCHAR(20) NOT NULL
        CHECK (vehicle_type IN ('MOTORBIKE', 'CAR', 'TRUCK', 'TUK_TUK', 'BICYCLE', 'BUS')),
    plate_number  VARCHAR(20)
);

CREATE TABLE IF NOT EXISTS victims (
    victim_id       BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    accident_id     BIGINT NOT NULL REFERENCES accidents(accident_id) ON DELETE CASCADE,
    vehicle_id      BIGINT REFERENCES vehicles(vehicle_id),
    full_name       VARCHAR(150),
    age             INT CHECK (age BETWEEN 0 AND 120),
    sex             CHAR(1) CHECK (sex IN ('M', 'F')),
    road_user_role  VARCHAR(20) NOT NULL
        CHECK (road_user_role IN ('DRIVER', 'PASSENGER', 'PEDESTRIAN')),
    helmet_worn     BOOLEAN,
    severity        VARCHAR(10) NOT NULL
        CHECK (severity IN ('MINOR', 'SERIOUS', 'FATAL')),
    hospital_id     INT REFERENCES hospitals(hospital_id),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- ---------- Real-time message to a hospital (the CDC demo) ----------
CREATE TABLE IF NOT EXISTS hospital_alerts (
    alert_id         BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    accident_id      BIGINT NOT NULL REFERENCES accidents(accident_id) ON DELETE CASCADE,
    hospital_id      INT NOT NULL REFERENCES hospitals(hospital_id),
    injured_count    INT NOT NULL CHECK (injured_count > 0),
    sent_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    acknowledged_at  TIMESTAMPTZ,
    CHECK (acknowledged_at IS NULL OR acknowledged_at >= sent_at)
);

-- ---------- Indexes for common lookups and incremental ETL ----------
CREATE INDEX IF NOT EXISTS ix_accidents_occurred   ON accidents(occurred_at);
CREATE INDEX IF NOT EXISTS ix_accidents_updated    ON accidents(updated_at);
CREATE INDEX IF NOT EXISTS ix_accidents_district   ON accidents(district_id);
CREATE INDEX IF NOT EXISTS ix_vehicles_accident    ON vehicles(accident_id);
CREATE INDEX IF NOT EXISTS ix_victims_accident     ON victims(accident_id);
CREATE INDEX IF NOT EXISTS ix_victims_updated      ON victims(updated_at);
CREATE INDEX IF NOT EXISTS ix_alerts_hospital      ON hospital_alerts(hospital_id, sent_at);

-- ---------- Reference data ----------
INSERT INTO provinces(name) VALUES
    ('Phnom Penh'), ('Kandal'), ('Siem Reap'), ('Battambang'), ('Preah Sihanouk')
ON CONFLICT (name) DO NOTHING;

INSERT INTO districts(province_id, name)
SELECT p.province_id, d.name
FROM (VALUES
    ('Phnom Penh', 'Chamkar Mon'), ('Phnom Penh', 'Daun Penh'),
    ('Phnom Penh', 'Sen Sok'),     ('Phnom Penh', 'Chbar Ampov'),
    ('Kandal', 'Ta Khmau'),        ('Kandal', 'Ponhea Leu'),
    ('Siem Reap', 'Siem Reap City'), ('Siem Reap', 'Puok'),
    ('Battambang', 'Battambang City'), ('Battambang', 'Moung Ruessei'),
    ('Preah Sihanouk', 'Sihanoukville'), ('Preah Sihanouk', 'Prey Nob')
) AS d(province, name)
JOIN provinces p ON p.name = d.province
ON CONFLICT (province_id, name) DO NOTHING;

INSERT INTO roads(road_code, road_type) VALUES
    ('NR1', 'NATIONAL'), ('NR4', 'NATIONAL'), ('NR5', 'NATIONAL'), ('NR6', 'NATIONAL'),
    ('Russian Blvd', 'CITY'), ('Monivong Blvd', 'CITY'), ('Sihanouk Blvd', 'CITY')
ON CONFLICT (road_code) DO NOTHING;

INSERT INTO hospitals(name, district_id, emergency_beds)
SELECT h.name, d.district_id, h.beds
FROM (VALUES
    ('Calmette Hospital', 'Daun Penh', 40),
    ('Khmer-Soviet Friendship Hospital', 'Chamkar Mon', 35),
    ('Kandal Provincial Hospital', 'Ta Khmau', 20),
    ('Siem Reap Provincial Hospital', 'Siem Reap City', 25),
    ('Battambang Provincial Hospital', 'Battambang City', 25),
    ('Preah Sihanouk Provincial Hospital', 'Sihanoukville', 20)
) AS h(name, district, beds)
JOIN districts d ON d.name = h.district
ON CONFLICT (name) DO NOTHING;
