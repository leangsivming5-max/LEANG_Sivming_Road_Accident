-- Road Accident Reporting: user accounts, roles and sign-in audit. Run inside road_oltp.
-- Each person registers with their own password; an admin approves the role they asked for.

CREATE TABLE IF NOT EXISTS app_users (
    user_id          BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username         VARCHAR(40) NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_.]{3,40}$'),
    full_name        VARCHAR(150) NOT NULL,
    phone            VARCHAR(30) NOT NULL,
    password_hash    TEXT NOT NULL,                 -- never the password itself
    requested_role   VARCHAR(20) NOT NULL
        CHECK (requested_role IN ('REPORTER', 'POLICE', 'HOSPITAL', 'JOURNALIST', 'ANALYST', 'ADMIN')),
    role             VARCHAR(20)
        CHECK (role IN ('REPORTER', 'POLICE', 'HOSPITAL', 'JOURNALIST', 'ANALYST', 'ADMIN')),
    reporter_type    VARCHAR(20) CHECK (reporter_type IN ('POLICE', 'AMBULANCE', 'CITIZEN')),
    hospital_id      INT REFERENCES hospitals(hospital_id),
    status           VARCHAR(10) NOT NULL DEFAULT 'PENDING'
        CHECK (status IN ('PENDING', 'ACTIVE', 'REJECTED', 'DISABLED')),
    failed_attempts  INT NOT NULL DEFAULT 0,
    locked_until     TIMESTAMPTZ,
    approved_by      BIGINT REFERENCES app_users(user_id),
    approved_at      TIMESTAMPTZ,
    last_login_at    TIMESTAMPTZ,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CHECK (status <> 'ACTIVE' OR role IS NOT NULL),
    CHECK (requested_role <> 'HOSPITAL' OR hospital_id IS NOT NULL)
);

-- Append-only log of sign-ins and account changes
CREATE TABLE IF NOT EXISTS auth_audit (
    event_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username     VARCHAR(40) NOT NULL,
    event_type   VARCHAR(30) NOT NULL,              -- REGISTERED, LOGIN_OK, LOGIN_FAILED, LOCKED, APPROVED ...
    detail       TEXT,
    ip_address   VARCHAR(45),
    created_at   TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS ix_auth_audit_user ON auth_audit(username, created_at);

-- Which account submitted each live report (NULL for simulated history)
ALTER TABLE accidents ADD COLUMN IF NOT EXISTS reported_by_user_id BIGINT REFERENCES app_users(user_id);
