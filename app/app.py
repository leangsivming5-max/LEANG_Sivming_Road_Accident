"""Road Accident Reporting: web form for reporters (police, ambulance crews, citizens).

Run from the project folder, with the .venv active:
    python app\\app.py
Then open http://localhost:5000
"""

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pg8000.native
from flask import Flask, redirect, render_template, request, url_for

ICT = timezone(timedelta(hours=7))  # Cambodia time
PROJECT_DIR = Path(__file__).resolve().parent.parent

CAUSES = ["SPEEDING", "DRUNK_DRIVING", "OVERTAKING", "NO_RIGHT_OF_WAY", "ROAD_CONDITION", "OTHER"]
WEATHER = ["CLEAR", "RAIN", "FOG"]
REPORTER_TYPES = ["POLICE", "AMBULANCE", "CITIZEN"]
VEHICLE_TYPES = ["MOTORBIKE", "CAR", "TRUCK", "TUK_TUK", "BICYCLE", "BUS"]
ROLES = ["DRIVER", "PASSENGER", "PEDESTRIAN"]
SEVERITIES = ["MINOR", "SERIOUS", "FATAL"]
MAX_VEHICLES = 5
MAX_VICTIMS = 8


def read_env():
    """Read KEY=VALUE lines from the project's .env file (quotes removed)."""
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


def connect():
    return pg8000.native.Connection(
        user="road_app",
        password=ENV.get("ROAD_APP_PASSWORD", ""),
        host="localhost",
        port=5440,
        database="road_oltp",
    )


def lookups(con):
    districts = con.run(
        "SELECT d.district_id, p.name || ' - ' || d.name FROM districts d "
        "JOIN provinces p USING (province_id) ORDER BY p.name, d.name"
    )
    roads = con.run("SELECT road_id, road_code FROM roads ORDER BY road_code")
    hospitals = con.run("SELECT hospital_id, name FROM hospitals ORDER BY name")
    return {"districts": districts, "roads": roads, "hospitals": hospitals}


def form_options(con):
    return dict(
        lookups(con),
        causes=CAUSES,
        weather=WEATHER,
        reporter_types=REPORTER_TYPES,
        vehicle_types=VEHICLE_TYPES,
        roles=ROLES,
        severities=SEVERITIES,
        max_vehicles=MAX_VEHICLES,
        max_victims=MAX_VICTIMS,
    )


def to_int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def parse_report(form, valid):
    """Check the form. Returns (report, errors)."""
    errors = []
    report = {}

    report["reporter_name"] = form.get("reporter_name", "").strip()
    report["reporter_phone"] = form.get("reporter_phone", "").strip()
    report["reporter_type"] = form.get("reporter_type", "")
    if not report["reporter_name"]:
        errors.append("Enter your name.")
    if not report["reporter_phone"].replace(" ", "").isdigit() or not 8 <= len(report["reporter_phone"].replace(" ", "")) <= 12:
        errors.append("Enter a phone number of 8 to 12 digits.")
    if report["reporter_type"] not in REPORTER_TYPES:
        errors.append("Choose who you are: police, ambulance or citizen.")

    try:
        occurred = datetime.strptime(form.get("occurred_at", ""), "%Y-%m-%dT%H:%M").replace(tzinfo=ICT)
        if occurred > datetime.now(ICT) + timedelta(minutes=5):
            errors.append("The accident time cannot be in the future.")
        report["occurred_at"] = occurred
    except ValueError:
        errors.append("Enter when the accident happened.")

    report["district_id"] = to_int(form.get("district_id"))
    if report["district_id"] not in valid["districts"]:
        errors.append("Choose the district.")
    report["road_id"] = to_int(form.get("road_id"))
    if form.get("road_id") and report["road_id"] not in valid["roads"]:
        errors.append("Choose a road from the list.")

    report["latitude"] = to_float(form.get("latitude")) if form.get("latitude") else None
    report["longitude"] = to_float(form.get("longitude")) if form.get("longitude") else None
    if report["latitude"] is not None and not 9 <= report["latitude"] <= 15:
        errors.append("Latitude must be between 9 and 15 (Cambodia).")
    if report["longitude"] is not None and not 102 <= report["longitude"] <= 108:
        errors.append("Longitude must be between 102 and 108 (Cambodia).")

    report["main_cause"] = form.get("main_cause", "")
    if report["main_cause"] not in CAUSES:
        errors.append("Choose the main cause.")
    report["weather"] = form.get("weather", "")
    if report["weather"] not in WEATHER:
        errors.append("Choose the weather.")

    vehicles = []
    for i in range(MAX_VEHICLES):
        vtype = form.get(f"vehicle_type_{i}", "")
        if not vtype:
            continue
        if vtype not in VEHICLE_TYPES:
            errors.append(f"Vehicle {i + 1}: choose a type.")
            continue
        vehicles.append({"index": i, "type": vtype, "plate": form.get(f"plate_{i}", "").strip().upper() or None})
    if not vehicles:
        errors.append("Add at least one vehicle.")
    report["vehicles"] = vehicles
    vehicle_indexes = {v["index"] for v in vehicles}

    victims = []
    for i in range(MAX_VICTIMS):
        severity = form.get(f"severity_{i}", "")
        if not severity:
            continue
        label = f"Victim {i + 1}"
        victim = {
            "name": form.get(f"victim_name_{i}", "").strip() or None,
            "age": to_int(form.get(f"age_{i}")) if form.get(f"age_{i}") else None,
            "sex": form.get(f"sex_{i}") or None,
            "role": form.get(f"role_{i}", ""),
            "vehicle": to_int(form.get(f"victim_vehicle_{i}")) if form.get(f"victim_vehicle_{i}") else None,
            "helmet": {"yes": True, "no": False}.get(form.get(f"helmet_{i}", "")),
            "severity": severity,
            "hospital_id": to_int(form.get(f"hospital_{i}")) if form.get(f"hospital_{i}") else None,
        }
        if severity not in SEVERITIES:
            errors.append(f"{label}: choose the severity.")
        if victim["role"] not in ROLES:
            errors.append(f"{label}: choose driver, passenger or pedestrian.")
        if victim["age"] is not None and not 0 <= victim["age"] <= 120:
            errors.append(f"{label}: age must be between 0 and 120.")
        if victim["sex"] not in (None, "M", "F"):
            errors.append(f"{label}: choose M or F.")
        if victim["role"] == "PEDESTRIAN":
            victim["vehicle"] = None
        elif victim["vehicle"] not in vehicle_indexes:
            errors.append(f"{label}: choose which vehicle they were on.")
        if victim["hospital_id"] is not None and victim["hospital_id"] not in valid["hospitals"]:
            errors.append(f"{label}: choose a hospital from the list.")
        victims.append(victim)
    report["victims"] = victims
    return report, errors


def save_report(con, report):
    """Insert the report in one transaction. Returns (accident_id, alerts)."""
    con.run("START TRANSACTION")
    try:
        found = con.run(
            "SELECT reporter_id FROM reporters WHERE phone = :phone AND reporter_type = :type LIMIT 1",
            phone=report["reporter_phone"],
            type=report["reporter_type"],
        )
        if found:
            reporter_id = found[0][0]
        else:
            reporter_id = con.run(
                "INSERT INTO reporters(full_name, phone, reporter_type) VALUES (:name, :phone, :type) "
                "RETURNING reporter_id",
                name=report["reporter_name"],
                phone=report["reporter_phone"],
                type=report["reporter_type"],
            )[0][0]

        hour = report["occurred_at"].hour
        accident_id = con.run(
            "INSERT INTO accidents(occurred_at, district_id, road_id, latitude, longitude, main_cause, "
            "weather, light_condition, status, reporter_id) VALUES (:occurred, :district, :road, :lat, :lon, "
            ":cause, :weather, :light, 'REPORTED', :reporter) RETURNING accident_id",
            occurred=report["occurred_at"],
            district=report["district_id"],
            road=report["road_id"],
            lat=report["latitude"],
            lon=report["longitude"],
            cause=report["main_cause"],
            weather=report["weather"],
            light="DAY" if 6 <= hour < 18 else "NIGHT",
            reporter=reporter_id,
        )[0][0]

        vehicle_ids = {}
        for vehicle in report["vehicles"]:
            vehicle_ids[vehicle["index"]] = con.run(
                "INSERT INTO vehicles(accident_id, vehicle_type, plate_number) VALUES (:a, :t, :p) "
                "RETURNING vehicle_id",
                a=accident_id,
                t=vehicle["type"],
                p=vehicle["plate"],
            )[0][0]

        injured_per_hospital = {}
        for victim in report["victims"]:
            con.run(
                "INSERT INTO victims(accident_id, vehicle_id, full_name, age, sex, road_user_role, helmet_worn, "
                "severity, hospital_id) VALUES (:a, :v, :n, :age, :sex, :role, :helmet, :sev, :h)",
                a=accident_id,
                v=vehicle_ids.get(victim["vehicle"]),
                n=victim["name"],
                age=victim["age"],
                sex=victim["sex"],
                role=victim["role"],
                helmet=victim["helmet"],
                sev=victim["severity"],
                h=victim["hospital_id"],
            )
            if victim["hospital_id"] and victim["severity"] != "FATAL":
                injured_per_hospital[victim["hospital_id"]] = injured_per_hospital.get(victim["hospital_id"], 0) + 1

        # One real-time alert per hospital that will receive injured people
        alerts = []
        for hospital_id, count in injured_per_hospital.items():
            con.run(
                "INSERT INTO hospital_alerts(accident_id, hospital_id, injured_count) VALUES (:a, :h, :c)",
                a=accident_id,
                h=hospital_id,
                c=count,
            )
            name = con.run("SELECT name FROM hospitals WHERE hospital_id = :h", h=hospital_id)[0][0]
            alerts.append((name, count))
        con.run("COMMIT")
        return accident_id, alerts
    except Exception:
        con.run("ROLLBACK")
        raise


app = Flask(__name__)


@app.get("/")
def home():
    return redirect(url_for("report_form"))


@app.get("/report")
def report_form():
    con = connect()
    try:
        return render_template("report.html", form={}, errors=[], **form_options(con))
    finally:
        con.close()


@app.post("/report")
def submit_report():
    con = connect()
    try:
        options = form_options(con)
        valid = {
            "districts": {row[0] for row in options["districts"]},
            "roads": {row[0] for row in options["roads"]},
            "hospitals": {row[0] for row in options["hospitals"]},
        }
        report, errors = parse_report(request.form, valid)
        if errors:
            return render_template("report.html", form=request.form, errors=errors, **options), 400
        accident_id, alerts = save_report(con, report)
        return render_template("success.html", accident_id=accident_id, alerts=alerts, report=report)
    finally:
        con.close()


@app.get("/reports")
def latest_reports():
    con = connect()
    try:
        rows = con.run(
            "SELECT a.accident_id, a.occurred_at, p.name || ' - ' || d.name, a.main_cause, a.status, "
            "(SELECT count(*) FROM victims v WHERE v.accident_id = a.accident_id), "
            "(SELECT count(*) FROM victims v WHERE v.accident_id = a.accident_id AND v.severity = 'FATAL') "
            "FROM accidents a JOIN districts d USING (district_id) JOIN provinces p USING (province_id) "
            "ORDER BY a.accident_id DESC LIMIT 20"
        )
        rows = [[r[0], r[1].astimezone(ICT), *r[2:]] for r in rows]  # show Cambodia time
        return render_template("reports.html", rows=rows)
    finally:
        con.close()


if __name__ == "__main__":
    if not ENV.get("ROAD_APP_PASSWORD"):
        raise SystemExit("ROAD_APP_PASSWORD is missing in .env")
    app.run(host="127.0.0.1", port=5000, debug=False)
