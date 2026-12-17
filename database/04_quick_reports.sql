-- Quick reports: anyone can report an accident without an account.
-- They must give a phone number and the location; police check the report later.
-- Run against road_oltp. Safe to run more than once.

ALTER TABLE accidents ADD COLUMN IF NOT EXISTS is_quick_report BOOLEAN NOT NULL DEFAULT FALSE;
ALTER TABLE accidents ADD COLUMN IF NOT EXISTS people_hurt VARCHAR(10);
ALTER TABLE accidents ADD COLUMN IF NOT EXISTS location_note VARCHAR(200);
ALTER TABLE accidents ADD COLUMN IF NOT EXISTS quick_note VARCHAR(500);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'accidents_people_hurt_check') THEN
        ALTER TABLE accidents ADD CONSTRAINT accidents_people_hurt_check
            CHECK (people_hurt IN ('NO', 'INJURED', 'DEAD', 'UNKNOWN'));
    END IF;
END $$;

-- Rate limit lookups (quick reports per IP address in the last minutes)
CREATE INDEX IF NOT EXISTS ix_auth_audit_ip ON auth_audit(ip_address, event_type, created_at);
