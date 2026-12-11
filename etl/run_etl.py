"""ETL: road_oltp (reports) -> road_dw (star schema).

Run from the project folder, with the .venv active:
    python etl\\run_etl.py

Each run rebuilds the fact tables from the current OLTP data inside one transaction,
so the warehouse is never half-loaded. Dimensions are updated in place (SCD Type 1).
Personal data (names, phones, plates) is never copied to the warehouse.
"""

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pg8000.native

ICT = timezone(timedelta(hours=7))  # Cambodia time
PROJECT_DIR = Path(__file__).resolve().parent.parent


def read_env():
    values = {}
    env_file = PROJECT_DIR / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                values[key.strip()] = value.strip().strip("'\"")
    return values


ENV = read_env()


def connect(database):
    return pg8000.native.Connection(
        user="road_app", password=ENV.get("ROAD_APP_PASSWORD", ""), host="localhost", port=5440, database=database
    )


# ---------- Transform helpers ----------
def holiday_name(day):
    """Approximate holiday windows. The real dates of Pchum Ben and the Water Festival follow the lunar calendar."""
    if day.month == 4 and 13 <= day.day <= 17:
        return "Khmer New Year"
    if (day.month == 9 and day.day >= 20) or (day.month == 10 and day.day <= 10):
        return "Pchum Ben"
    if day.month == 11 and 1 <= day.day <= 10:
        return "Water Festival"
    if day.month == 1 and day.day == 1:
        return "New Year's Day"
    return None


def date_key(day):
    return day.year * 10000 + day.month * 100 + day.day


def age_group(age):
    if age is None:
        return "UNKNOWN"
    if age <= 17:
        return "0-17"
    if age <= 25:
        return "18-25"
    if age <= 35:
        return "26-35"
    if age <= 50:
        return "36-50"
    return "51+"


def helmet_status(vehicle_type, helmet):
    if vehicle_type != "MOTORBIKE":
        return "NOT_APPLICABLE"
    if helmet is None:
        return "UNKNOWN"
    return "WORN" if helmet else "NOT_WORN"


# ---------- Load steps ----------
def load_dim_date(dw, first, last):
    day = first
    while day <= last:
        dw.run(
            "INSERT INTO dim_date VALUES (:k, :d, :y, :q, :m, :mn, :dow, :dn, :we, :hol, :season) "
            "ON CONFLICT (date_key) DO UPDATE SET holiday_name = EXCLUDED.holiday_name",
            k=date_key(day),
            d=day,
            y=day.year,
            q=(day.month - 1) // 3 + 1,
            m=day.month,
            mn=day.strftime("%B"),
            dow=day.isoweekday(),
            dn=day.strftime("%A"),
            we=day.isoweekday() >= 6,
            hol=holiday_name(day),
            season="WET" if 5 <= day.month <= 10 else "DRY",
        )
        day += timedelta(days=1)


def load_small_dimensions(oltp, dw):
    """SCD Type 1: insert new rows, overwrite changed names."""
    for district_id, district, province in oltp.run(
        "SELECT d.district_id, d.name, p.name FROM districts d JOIN provinces p USING (province_id)"
    ):
        dw.run(
            "INSERT INTO dim_location(district_id, district_name, province_name) VALUES (:i, :d, :p) "
            "ON CONFLICT (district_id) DO UPDATE SET district_name = EXCLUDED.district_name, "
            "province_name = EXCLUDED.province_name",
            i=district_id,
            d=district,
            p=province,
        )
    for road_id, code, road_type in oltp.run("SELECT road_id, road_code, road_type FROM roads"):
        dw.run(
            "INSERT INTO dim_road(road_key, road_id, road_code, road_type) VALUES (:i, :i, :c, :t) "
            "ON CONFLICT (road_key) DO UPDATE SET road_code = EXCLUDED.road_code, road_type = EXCLUDED.road_type",
            i=road_id,
            c=code,
            t=road_type,
        )


def key_map(dw, sql):
    """Build {business values -> surrogate key} from a dimension."""
    return {tuple(row[1:]): row[0] for row in dw.run(sql)}


def profile_key(dw, cache, profile):
    if profile not in cache:
        cache[profile] = dw.run(
            "INSERT INTO dim_victim_profile(age_group, sex, road_user_role, vehicle_type, helmet_status, severity) "
            "VALUES (:a, :s, :r, :v, :h, :sev) ON CONFLICT (age_group, sex, road_user_role, vehicle_type, "
            "helmet_status, severity) DO UPDATE SET severity = EXCLUDED.severity RETURNING profile_key",
            a=profile[0],
            s=profile[1],
            r=profile[2],
            v=profile[3],
            h=profile[4],
            sev=profile[5],
        )[0][0]
    return cache[profile]


def run():
    started = datetime.now(ICT)
    print("Connecting to road_oltp and road_dw...")
    oltp = connect("road_oltp")
    dw = connect("road_dw")
    try:
        # Extract (Cambodia local time decides the day and the hour)
        accidents = oltp.run(
            "SELECT a.accident_id, (a.occurred_at AT TIME ZONE 'Asia/Phnom_Penh'), a.district_id, a.road_id, "
            "a.main_cause, a.weather, "
            "(SELECT count(*) FROM vehicles v WHERE v.accident_id = a.accident_id), "
            "(SELECT count(*) FROM vehicles v WHERE v.accident_id = a.accident_id AND v.vehicle_type = 'MOTORBIKE') "
            "FROM accidents a ORDER BY a.accident_id"
        )
        victims = oltp.run(
            "SELECT vi.victim_id, vi.accident_id, vi.age, vi.sex, vi.road_user_role, v.vehicle_type, "
            "vi.helmet_worn, vi.severity, vi.hospital_id IS NOT NULL "
            "FROM victims vi LEFT JOIN vehicles v USING (vehicle_id) ORDER BY vi.victim_id"
        )
        print(f"Read {len(accidents)} accidents and {len(victims)} victims.")
        if not accidents:
            print("Nothing to load.")
            return

        dw.run("START TRANSACTION")
        days = [row[1].date() for row in accidents]
        load_dim_date(dw, min(days), max(days))
        load_small_dimensions(oltp, dw)
        locations = key_map(dw, "SELECT location_key, district_id FROM dim_location")
        conditions = key_map(dw, "SELECT conditions_key, main_cause, weather FROM dim_conditions")
        profiles = key_map(
            dw,
            "SELECT profile_key, age_group, sex, road_user_role, vehicle_type, helmet_status, severity "
            "FROM dim_victim_profile",
        )

        # Count victims per accident and severity
        counts = {}
        for _, accident_id, *_rest in victims:
            counts.setdefault(accident_id, {"total": 0, "FATAL": 0, "SERIOUS": 0, "MINOR": 0})
        for row in victims:
            c = counts[row[1]]
            c["total"] += 1
            c[row[7]] += 1

        # Facts are rebuilt each run, so changed or deleted reports are always reflected.
        dw.run("TRUNCATE fact_victim, fact_accident")
        accident_keys = {}
        for accident_id, occurred, district_id, road_id, cause, weather, vehicles, motorbikes in accidents:
            c = counts.get(accident_id, {"total": 0, "FATAL": 0, "SERIOUS": 0, "MINOR": 0})
            keys = {
                "date": date_key(occurred.date()),
                "location": locations[(district_id,)],
                "conditions": conditions[(cause, weather)],
            }
            accident_keys[accident_id] = keys
            dw.run(
                "INSERT INTO fact_accident VALUES (:id, :d, :t, :l, :r, :c, :veh, :vic, :dead, :ser, :min, :moto)",
                id=accident_id,
                d=keys["date"],
                t=occurred.hour,
                l=keys["location"],
                r=road_id or 0,
                c=keys["conditions"],
                veh=vehicles,
                vic=c["total"],
                dead=c["FATAL"],
                ser=c["SERIOUS"],
                min=c["MINOR"],
                moto=motorbikes,
            )

        for victim_id, accident_id, age, sex, role, vehicle_type, helmet, severity, hospital in victims:
            keys = accident_keys[accident_id]
            profile = (
                age_group(age),
                sex or "UNKNOWN",
                role,
                vehicle_type or "NONE",
                helmet_status(vehicle_type, helmet),
                severity,
            )
            dw.run(
                "INSERT INTO fact_victim VALUES (:id, :a, :d, :l, :c, :p, :fatal, :hosp)",
                id=victim_id,
                a=accident_id,
                d=keys["date"],
                l=keys["location"],
                c=keys["conditions"],
                p=profile_key(dw, profiles, profile),
                fatal=1 if severity == "FATAL" else 0,
                hosp=1 if hospital else 0,
            )

        dw.run(
            "INSERT INTO etl_audit(started_at, finished_at, accidents, victims, status, message) "
            "VALUES (:s, :f, :a, :v, 'SUCCESS', 'Full reload of facts')",
            s=started,
            f=datetime.now(ICT),
            a=len(accidents),
            v=len(victims),
        )
        dw.run("COMMIT")
        print("=" * 50)
        print("ETL COMPLETED SUCCESSFULLY")
        print(f"fact_accident: {len(accidents)} rows   fact_victim: {len(victims)} rows")
        print(f"Took {(datetime.now(ICT) - started).total_seconds():.1f} s")
        print("=" * 50)
    except Exception as error:
        try:
            dw.run("ROLLBACK")
            dw.run(
                "INSERT INTO etl_audit(started_at, finished_at, status, message) VALUES (:s, :f, 'FAILED', :m)",
                s=started,
                f=datetime.now(ICT),
                m=str(error)[:500],
            )
        finally:
            print(f"ETL FAILED: {error}")
        raise
    finally:
        oltp.close()
        dw.close()


if __name__ == "__main__":
    if not ENV.get("ROAD_APP_PASSWORD"):
        raise SystemExit("ROAD_APP_PASSWORD is missing in .env")
    run()
