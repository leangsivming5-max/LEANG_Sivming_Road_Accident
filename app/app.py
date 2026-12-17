"""Road Accident Reporting: web app with accounts, roles and masking.

Roles and what they can do:
    (guest)     quick report without an account at /quick-report (phone + location required)
    REPORTER    submit reports, see their own reports
    POLICE      submit reports, see every report with full details
    HOSPITAL    see alerts for their own hospital, victims without names
    JOURNALIST  see statistics only (counts, no individuals)
    ANALYST     see statistics only
    ADMIN       approve accounts, plus everything above

Run from the project folder, with the .venv active:
    python app\\app.py
Then open http://localhost:5000
"""

import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps
from pathlib import Path
from urllib.parse import urlparse

import pg8000.native
from flask import Flask, abort, flash, g, redirect, render_template, request, session, url_for

from security import (
    LOCK_MINUTES,
    MAX_FAILED_ATTEMPTS,
    hash_password,
    mask_name,
    mask_phone,
    password_problems,
    verify_password,
)

ICT = timezone(timedelta(hours=7))  # Cambodia time
ASSET_VERSION = "3"  # bump after changing static/css or static/js so browsers fetch the new files

# Checked when the username does not exist, so a wrong username takes as long as a wrong password.
DUMMY_HASH = hash_password(secrets.token_urlsafe(16))
PROJECT_DIR = Path(__file__).resolve().parent.parent

CAUSES = ["SPEEDING", "DRUNK_DRIVING", "OVERTAKING", "NO_RIGHT_OF_WAY", "ROAD_CONDITION", "OTHER"]
WEATHER = ["CLEAR", "RAIN", "FOG"]
VEHICLE_TYPES = ["MOTORBIKE", "CAR", "TRUCK", "TUK_TUK", "BICYCLE", "BUS"]
ROLES = ["DRIVER", "PASSENGER", "PEDESTRIAN"]
SEVERITIES = ["MINOR", "SERIOUS", "FATAL"]
MAX_VEHICLES = 5
MAX_VICTIMS = 8

# Roles a person may ask for when registering (ADMIN is created with create_admin.py)
REQUESTABLE_ROLES = {
    "REPORTER_CITIZEN": ("REPORTER", "CITIZEN", "Reporter - citizen"),
    "REPORTER_AMBULANCE": ("REPORTER", "AMBULANCE", "Reporter - ambulance crew"),
    "POLICE": ("POLICE", "POLICE", "Police officer"),
    "HOSPITAL": ("HOSPITAL", None, "Hospital staff"),
    "JOURNALIST": ("JOURNALIST", None, "Journalist"),
    "ANALYST": ("ANALYST", None, "Analyst"),
}
# Organization join codes: everyone except citizen reporters must type their organization's code
# when registering. The codes live in .env only (never in Git). Each person still has their own password.
ORG_CODE_KEYS = {
    "REPORTER_AMBULANCE": "ORG_CODE_AMBULANCE",
    "POLICE": "ORG_CODE_POLICE",
    "HOSPITAL": "ORG_CODE_HOSPITAL",
    "JOURNALIST": "ORG_CODE_JOURNALIST",
    "ANALYST": "ORG_CODE_ANALYST",
}
# Quick report: no account needed, but a phone number and the location are required.
PEOPLE_HURT = {
    "INJURED": "Yes, someone is injured",
    "DEAD": "Yes, someone may have died",
    "NO": "No one is hurt",
    "UNKNOWN": "I don't know",
}
QUICK_LIMIT = 3  # quick reports per IP address ...
QUICK_WINDOW_MINUTES = 10  # ... in this many minutes (stops floods of fake reports)

# Report status changes police/admin may make: current status -> {new status: button label}
STATUS_ACTIONS = {
    "REPORTED": {"CONFIRMED": "Confirm", "CLOSED": "Close"},
    "CONFIRMED": {"CLOSED": "Close"},
    "CLOSED": {"CONFIRMED": "Reopen"},
}

CAN_REPORT = {"REPORTER", "POLICE", "ADMIN"}
CAN_SEE_ALL_REPORTS = {"POLICE", "ADMIN"}
CAN_SEE_STATS = {"JOURNALIST", "ANALYST", "POLICE", "ADMIN"}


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


def connect(database="road_oltp"):
    return pg8000.native.Connection(
        user="road_app",
        password=ENV.get("ROAD_APP_PASSWORD", ""),
        host="localhost",
        port=5440,
        database=database,
    )


def db():
    """One OLTP connection per request."""
    if "db" not in g:
        g.db = connect()
    return g.db


def rows_as_dicts(con, sql, **params):
    rows = con.run(sql, **params)
    names = [c["name"] for c in con.columns]
    return [dict(zip(names, row)) for row in rows]


def audit(username, event_type, detail=None):
    db().run(
        "INSERT INTO auth_audit(username, event_type, detail, ip_address) VALUES (:u, :e, :d, :ip)",
        u=username,
        e=event_type,
        d=detail,
        ip=request.remote_addr,
    )


def password_stamp(password_hash):
    """Short fingerprint of the stored hash, kept in the session.
    When the password changes the stamp changes, so every older session stops working."""
    return hashlib.sha256(password_hash.encode()).hexdigest()[:16]


def safe_next(target):
    """Only follow ?next= to a page on this site (blocks //evil.com and /\\evil.com)."""
    if not target.startswith("/") or "\\" in target:
        return url_for("home")
    parsed = urlparse(target)
    return target if not parsed.scheme and not parsed.netloc else url_for("home")


app = Flask(__name__)
app.secret_key = ENV.get("FLASK_SECRET_KEY", "")
app.config.update(SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE="Lax", PERMANENT_SESSION_LIFETIME=timedelta(hours=8))


@app.teardown_appcontext
def close_db(_error):
    con = g.pop("db", None)
    if con is not None:
        con.close()


# ---------- Sessions, roles and CSRF ----------
@app.before_request
def load_user_and_check_csrf():
    g.user = None
    user_id = session.get("user_id")
    if user_id:
        found = rows_as_dicts(
            db(),
            "SELECT u.user_id, u.username, u.full_name, u.phone, u.role, u.reporter_type, u.hospital_id, "
            "u.password_hash, h.name AS hospital_name FROM app_users u LEFT JOIN hospitals h USING (hospital_id) "
            "WHERE u.user_id = :id AND u.status = 'ACTIVE'",
            id=user_id,
        )
        if found and secrets.compare_digest(session.get("pw", ""), password_stamp(found[0]["password_hash"])):
            g.user = found[0]
            del g.user["password_hash"]
        else:
            session.clear()  # account disabled or removed, or password changed since this sign-in
    if request.method == "POST":
        sent = request.form.get("csrf", "")
        if not session.get("csrf") or not secrets.compare_digest(sent, session["csrf"]):
            abort(400, "Form expired. Go back, reload the page and try again.")


@app.context_processor
def template_helpers():
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(32)
    return {
        "user": g.get("user"),
        "csrf": session["csrf"],
        "CAN_REPORT": CAN_REPORT,
        "CAN_SEE_ALL_REPORTS": CAN_SEE_ALL_REPORTS,
        "CAN_SEE_STATS": CAN_SEE_STATS,
        "nav_counts": nav_counts(g.get("user")),
        "asset_version": ASSET_VERSION,
    }


def nav_counts(user):
    """Small numbers shown next to sidebar links (work waiting for this user)."""
    counts = {"pending_users": 0, "open_alerts": 0}
    if not user:
        return counts
    try:
        if user["role"] == "ADMIN":
            counts["pending_users"] = db().run("SELECT count(*) FROM app_users WHERE status = 'PENDING'")[0][0]
        elif user["role"] == "HOSPITAL":
            counts["open_alerts"] = db().run(
                "SELECT count(*) FROM hospital_alerts WHERE hospital_id = :h AND acknowledged_at IS NULL",
                h=user["hospital_id"],
            )[0][0]
    except Exception:  # never break a page (or an error page) because of a badge
        pass
    return counts


def login_required(*roles):
    def decorator(view):
        @wraps(view)
        def wrapper(*args, **kwargs):
            if g.user is None:
                return redirect(url_for("login", next=request.path))
            if roles and g.user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapper

    return decorator


@app.errorhandler(403)
def forbidden(_error):
    return render_template("message.html", title="Not allowed", text="Your role cannot open this page.", kind="lock"), 403


@app.errorhandler(400)
def bad_request(error):
    return render_template("message.html", title="Something went wrong", text=error.description, kind="warn"), 400


@app.errorhandler(404)
def not_found(_error):
    return render_template(
        "message.html", title="Page not found", text="This page or record does not exist.", kind="warn"
    ), 404


@app.errorhandler(500)
def server_error(_error):
    return render_template(
        "message.html", title="Server error", text="Something failed on our side. Please try again.", kind="warn"
    ), 500


# ---------- Accounts ----------
@app.get("/")
def home():
    if g.user is None:
        return redirect(url_for("login"))
    role = g.user["role"]
    if role == "HOSPITAL":
        return redirect(url_for("hospital_alerts"))
    if role in ("JOURNALIST", "ANALYST"):
        return redirect(url_for("statistics"))
    if role == "ADMIN":
        return redirect(url_for("admin_users"))
    return redirect(url_for("report_form"))


@app.route("/register", methods=["GET", "POST"])
def register():
    hospitals = db().run("SELECT hospital_id, name FROM hospitals ORDER BY name")
    form = request.form if request.method == "POST" else {}
    errors = []
    if request.method == "POST":
        username = form.get("username", "").strip().lower()
        full_name = form.get("full_name", "").strip()
        phone = form.get("phone", "").replace(" ", "")
        password = form.get("password", "")
        choice = form.get("requested_role", "")
        hospital_id = int(form["hospital_id"]) if form.get("hospital_id", "").isdigit() else None

        if not (3 <= len(username) <= 40 and all(c.isalnum() or c in "_." for c in username) and username.isascii()):
            errors.append("Username: 3 to 40 letters, digits, _ or . (no spaces).")
        if not full_name:
            errors.append("Enter your full name.")
        if not (phone.isdigit() and 8 <= len(phone) <= 12):
            errors.append("Phone: 8 to 12 digits.")
        errors += password_problems(password, username)
        if password != form.get("password_again", ""):
            errors.append("The two passwords are different.")
        if choice not in REQUESTABLE_ROLES:
            errors.append("Choose the role you need.")
        elif choice == "HOSPITAL" and hospital_id not in {h[0] for h in hospitals}:
            errors.append("Choose your hospital.")
        if choice in ORG_CODE_KEYS:
            expected = ENV.get(ORG_CODE_KEYS[choice], "")
            sent = form.get("org_code", "")
            if not expected:
                errors.append("Registration for this role is closed. Contact the admin.")
            elif not secrets.compare_digest(sent.encode(), expected.encode()):
                errors.append("Wrong organization code. Ask your organization for it.")
                audit(username or "(empty)", "REGISTER_BAD_CODE", f"for {choice}")
        if not errors and db().run("SELECT 1 FROM app_users WHERE username = :u", u=username):
            errors.append("That username is taken. Choose another one.")

        if not errors:
            role, reporter_type, _label = REQUESTABLE_ROLES[choice]
            db().run(
                "INSERT INTO app_users(username, full_name, phone, password_hash, requested_role, reporter_type, "
                "hospital_id) VALUES (:u, :n, :p, :h, :r, :t, :hid)",
                u=username,
                n=full_name,
                p=phone,
                h=hash_password(password),
                r=role,
                t=reporter_type,
                hid=hospital_id if role == "HOSPITAL" else None,
            )
            audit(username, "REGISTERED", f"requested {role}")
            return render_template(
                "message.html",
                title="Account requested",
                text="Your account was created. An admin must approve it before you can sign in.",
            )
    return render_template(
        "register.html",
        form=form,
        errors=errors,
        hospitals=hospitals,
        roles=REQUESTABLE_ROLES,
        code_roles=set(ORG_CODE_KEYS),
    ), (400 if errors else 200)


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip().lower()
        password = request.form.get("password", "")
        found = rows_as_dicts(
            db(),
            "SELECT user_id, password_hash, status, failed_attempts, locked_until FROM app_users WHERE username = :u",
            u=username,
        )
        now = datetime.now(ICT)
        account = found[0] if found else None
        # Always run the slow hash check, even for unknown usernames, so timing does not reveal which exist.
        password_ok = verify_password(account["password_hash"] if account else DUMMY_HASH, password)
        if account and account["locked_until"] and account["locked_until"] > now:
            error = f"Too many wrong passwords. Try again after {account['locked_until'].astimezone(ICT):%H:%M}."
            audit(username, "LOGIN_BLOCKED", "account locked")
        elif account and password_ok:
            if account["status"] == "PENDING":
                error = "Your account is waiting for admin approval."
            elif account["status"] != "ACTIVE":
                error = "This account cannot sign in. Contact the admin."
            else:
                db().run(
                    "UPDATE app_users SET failed_attempts = 0, locked_until = NULL, last_login_at = NOW() "
                    "WHERE user_id = :id",
                    id=account["user_id"],
                )
                audit(username, "LOGIN_OK")
                session.clear()  # new session on sign-in
                session["user_id"] = account["user_id"]
                session["pw"] = password_stamp(account["password_hash"])
                session.permanent = True
                return redirect(safe_next(request.args.get("next", "")))
        else:
            # Same message whether the username exists or not, so accounts cannot be guessed.
            error = "Wrong username or password."
            if account:
                attempts = account["failed_attempts"] + 1
                locked = now + timedelta(minutes=LOCK_MINUTES) if attempts >= MAX_FAILED_ATTEMPTS else None
                db().run(
                    "UPDATE app_users SET failed_attempts = :a, locked_until = :l WHERE user_id = :id",
                    a=0 if locked else attempts,
                    l=locked,
                    id=account["user_id"],
                )
                audit(username, "LOCKED" if locked else "LOGIN_FAILED", f"attempt {attempts}")
                if locked:
                    error = f"Too many wrong passwords. The account is locked for {LOCK_MINUTES} minutes."
            else:
                audit(username or "(empty)", "LOGIN_FAILED", "unknown username")
    return render_template("login.html", error=error), (401 if error else 200)


@app.post("/logout")
def logout():
    if g.user:
        audit(g.user["username"], "LOGOUT")
    session.clear()
    return redirect(url_for("login"))


@app.route("/account/password", methods=["GET", "POST"])
@login_required()
def change_password():
    errors = []
    if request.method == "POST":
        current = db().run("SELECT password_hash FROM app_users WHERE user_id = :id", id=g.user["user_id"])[0][0]
        new = request.form.get("new_password", "")
        if not verify_password(current, request.form.get("current_password", "")):
            errors.append("Your current password is wrong.")
        errors += password_problems(new, g.user["username"])
        if new != request.form.get("new_password_again", ""):
            errors.append("The two new passwords are different.")
        if not errors and verify_password(current, new):
            errors.append("Choose a password different from the current one.")
        if not errors:
            new_hash = hash_password(new)
            db().run(
                "UPDATE app_users SET password_hash = :h WHERE user_id = :id",
                h=new_hash,
                id=g.user["user_id"],
            )
            # Keep this session signed in; every other session for this account is now signed out.
            session["pw"] = password_stamp(new_hash)
            audit(g.user["username"], "PASSWORD_CHANGED")
            flash("Your password was changed.")
            return redirect(url_for("home"))
    return render_template("password.html", errors=errors), (400 if errors else 200)


# ---------- Admin ----------
@app.get("/admin/users")
@login_required("ADMIN")
def admin_users():
    users = rows_as_dicts(
        db(),
        "SELECT u.user_id, u.username, u.full_name, u.phone, u.requested_role, u.role, u.reporter_type, u.status, "
        "u.created_at, u.last_login_at, u.locked_until, h.name AS hospital_name "
        "FROM app_users u LEFT JOIN hospitals h USING (hospital_id) "
        "ORDER BY (u.status = 'PENDING') DESC, u.created_at DESC",
    )
    now = datetime.now(ICT)
    for u in users:
        u["phone"] = mask_phone(u["phone"])
        u["created_at"] = u["created_at"].astimezone(ICT)
        u["last_login_at"] = u["last_login_at"].astimezone(ICT) if u["last_login_at"] else None
        u["is_locked"] = bool(u["locked_until"] and u["locked_until"] > now)
    return render_template("admin_users.html", users=users)


@app.post("/admin/users/<int:user_id>/<action>")
@login_required("ADMIN")
def admin_user_action(user_id, action):
    if user_id == g.user["user_id"]:
        abort(400, "You cannot change your own account here.")
    target = rows_as_dicts(db(), "SELECT username, requested_role FROM app_users WHERE user_id = :id", id=user_id)
    if not target:
        abort(404)
    if action == "approve":
        db().run(
            "UPDATE app_users SET status = 'ACTIVE', role = requested_role, approved_by = :me, approved_at = NOW() "
            "WHERE user_id = :id",
            me=g.user["user_id"],
            id=user_id,
        )
    elif action == "reject":
        db().run("UPDATE app_users SET status = 'REJECTED' WHERE user_id = :id AND status = 'PENDING'", id=user_id)
    elif action == "disable":
        db().run("UPDATE app_users SET status = 'DISABLED' WHERE user_id = :id", id=user_id)
    elif action == "unlock":
        db().run("UPDATE app_users SET failed_attempts = 0, locked_until = NULL WHERE user_id = :id", id=user_id)
    else:
        abort(404)
    audit(target[0]["username"], action.upper(), f"by {g.user['username']}")
    flash(f"{target[0]['username']}: {action} done.")
    return redirect(url_for("admin_users"))


# ---------- Reports ----------
def form_options():
    con = db()
    return dict(
        districts=con.run(
            "SELECT d.district_id, p.name || ' - ' || d.name FROM districts d "
            "JOIN provinces p USING (province_id) ORDER BY p.name, d.name"
        ),
        roads=con.run("SELECT road_id, road_code FROM roads ORDER BY road_code"),
        hospitals=con.run("SELECT hospital_id, name FROM hospitals ORDER BY name"),
        causes=CAUSES,
        weather=WEATHER,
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


def parse_quick_report(form, valid):
    """Check the short form used without an account. Returns (report, errors).
    Phone and location (district + GPS or a landmark) are required; the rest is optional."""
    errors = []
    report = {"road_id": None, "vehicles": [], "victims": []}

    phone = re.sub(r"[\s\-().]", "", form.get("phone", ""))
    if not re.fullmatch(r"\+?\d{8,15}", phone):
        errors.append("Enter your phone number (8 to 15 digits) so police can call you back.")
    report["phone"] = phone
    report["reporter_name"] = form.get("reporter_name", "").strip()[:150] or "Guest reporter"

    report["district_id"] = to_int(form.get("district_id"))
    if report["district_id"] not in valid["districts"]:
        errors.append("Choose the district where the accident happened.")
    report["latitude"] = to_float(form.get("latitude")) if form.get("latitude") else None
    report["longitude"] = to_float(form.get("longitude")) if form.get("longitude") else None
    if (report["latitude"] is None) != (report["longitude"] is None):
        errors.append("The GPS location was incomplete. Tap \"Use my location\" again.")
    if report["latitude"] is not None and not 9 <= report["latitude"] <= 15:
        errors.append("Latitude must be between 9 and 15 (Cambodia).")
    if report["longitude"] is not None and not 102 <= report["longitude"] <= 108:
        errors.append("Longitude must be between 102 and 108 (Cambodia).")
    report["location_note"] = form.get("location_note", "").strip()[:200] or None
    if report["latitude"] is None and not report["location_note"]:
        errors.append("Tap \"Use my location\" or describe the place (a landmark, street or village).")

    if form.get("when_mode") == "earlier" and not form.get("occurred_at"):
        errors.append("Choose the date and time, or pick \"Right now\".")
    elif form.get("when_mode") != "now" and form.get("occurred_at"):
        try:
            occurred = datetime.strptime(form["occurred_at"], "%Y-%m-%dT%H:%M").replace(tzinfo=ICT)
            if occurred > datetime.now(ICT) + timedelta(minutes=5):
                errors.append("The accident time cannot be in the future.")
            report["occurred_at"] = occurred
        except ValueError:
            errors.append("The accident time is not valid.")
    else:
        report["occurred_at"] = datetime.now(ICT)  # in a hurry: it is happening now

    report["people_hurt"] = form.get("people_hurt", "")
    if report["people_hurt"] not in PEOPLE_HURT:
        errors.append("Tell us if anyone is hurt.")
    report["main_cause"] = form.get("main_cause") or "OTHER"
    if report["main_cause"] not in CAUSES:
        errors.append("Choose the main cause from the list.")
    report["weather"] = form.get("weather") or "CLEAR"
    if report["weather"] not in WEATHER:
        errors.append("Choose the weather from the list.")
    report["quick_note"] = form.get("quick_note", "").strip()[:500] or None
    return report, errors


def save_report(con, report, user):
    """Insert the report in one transaction. Returns (accident_id, alerts).
    user is the signed-in account, or a guest dict (user_id None) for a quick report."""
    con.run("START TRANSACTION")
    try:
        reporter_type = user["reporter_type"] or ("POLICE" if user["role"] in ("POLICE", "ADMIN") else "CITIZEN")
        found = con.run(
            "SELECT reporter_id FROM reporters WHERE phone = :phone AND reporter_type = :type AND full_name = :name "
            "LIMIT 1",
            phone=user["phone"],
            type=reporter_type,
            name=user["full_name"],
        )
        if found:
            reporter_id = found[0][0]
        else:
            reporter_id = con.run(
                "INSERT INTO reporters(full_name, phone, reporter_type) VALUES (:name, :phone, :type) "
                "RETURNING reporter_id",
                name=user["full_name"],
                phone=user["phone"],
                type=reporter_type,
            )[0][0]

        hour = report["occurred_at"].hour
        accident_id = con.run(
            "INSERT INTO accidents(occurred_at, district_id, road_id, latitude, longitude, main_cause, weather, "
            # LEAST(..., NOW()): the PC clock can run slightly ahead of the database clock, and the
            # table requires occurred_at <= created_at, so never store a time after the database's now.
            "light_condition, status, reporter_id, reported_by_user_id) "
            "VALUES (LEAST(CAST(:occurred AS TIMESTAMPTZ), NOW()), :district, :road, :lat, :lon, :cause, :weather, "
            ":light, 'REPORTED', :reporter, :uid) RETURNING accident_id",
            occurred=report["occurred_at"],
            district=report["district_id"],
            road=report["road_id"],
            lat=report["latitude"],
            lon=report["longitude"],
            cause=report["main_cause"],
            weather=report["weather"],
            light="DAY" if 6 <= hour < 18 else "NIGHT",
            reporter=reporter_id,
            uid=user["user_id"],
        )[0][0]
        if report.get("is_quick"):
            con.run(
                "UPDATE accidents SET is_quick_report = TRUE, people_hurt = :hurt, location_note = :place, "
                "quick_note = :note WHERE accident_id = :a",
                hurt=report["people_hurt"],
                place=report["location_note"],
                note=report["quick_note"],
                a=accident_id,
            )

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


@app.get("/report")
@login_required(*CAN_REPORT)
def report_form():
    return render_template("report.html", form={}, errors=[], **form_options())


@app.post("/report")
@login_required(*CAN_REPORT)
def submit_report():
    options = form_options()
    valid = {
        "districts": {row[0] for row in options["districts"]},
        "roads": {row[0] for row in options["roads"]},
        "hospitals": {row[0] for row in options["hospitals"]},
    }
    report, errors = parse_report(request.form, valid)
    if errors:
        return render_template("report.html", form=request.form, errors=errors, **options), 400
    accident_id, alerts = save_report(db(), report, g.user)
    return render_template("success.html", accident_id=accident_id, alerts=alerts, report=report)


def quick_options():
    con = db()
    return dict(
        districts=con.run(
            "SELECT d.district_id, p.name || ' - ' || d.name FROM districts d "
            "JOIN provinces p USING (province_id) ORDER BY p.name, d.name"
        ),
        causes=CAUSES,
        weather=WEATHER,
        people_hurt=PEOPLE_HURT,
    )


@app.route("/quick-report", methods=["GET", "POST"])
def quick_report():
    """Report without an account (citizens in a hurry). Phone and location are required."""
    options = quick_options()
    if request.method == "GET":
        return render_template("quick_report.html", form={}, errors=[], **options)

    ip = request.remote_addr
    recent = db().run(
        "SELECT count(*) FROM auth_audit WHERE event_type = 'QUICK_REPORT' AND ip_address = :ip "
        "AND created_at > NOW() - make_interval(mins => :m)",
        ip=ip,
        m=QUICK_WINDOW_MINUTES,
    )[0][0]
    if recent >= QUICK_LIMIT:
        errors = [
            f"Too many quick reports from this device. Wait {QUICK_WINDOW_MINUTES} minutes, "
            "or call 117 (police) / 119 (ambulance)."
        ]
        return render_template("quick_report.html", form=request.form, errors=errors, **options), 429

    report, errors = parse_quick_report(request.form, {"districts": {row[0] for row in options["districts"]}})
    if errors:
        return render_template("quick_report.html", form=request.form, errors=errors, **options), 400
    report["is_quick"] = True
    guest = {
        "user_id": None,
        "role": "GUEST",
        "reporter_type": "CITIZEN",
        "full_name": report["reporter_name"],
        "phone": report["phone"],
    }
    accident_id, _alerts = save_report(db(), report, guest)
    audit("(guest)", "QUICK_REPORT", f"accident {accident_id}")
    return render_template(
        "message.html",
        title=f"Report #{accident_id} sent",
        text="Thank you. Police will check it and may call you back. "
        "If someone is badly hurt, also call 119 (ambulance) or 117 (police).",
        kind="ok",
    )


@app.get("/reports")
@login_required(*CAN_REPORT)
def latest_reports():
    only_mine = g.user["role"] not in CAN_SEE_ALL_REPORTS
    rows = db().run(
        "SELECT a.accident_id, a.occurred_at, p.name || ' - ' || d.name, a.main_cause, a.status, "
        "(SELECT count(*) FROM victims v WHERE v.accident_id = a.accident_id), "
        "(SELECT count(*) FROM victims v WHERE v.accident_id = a.accident_id AND v.severity = 'FATAL'), "
        "a.is_quick_report, a.people_hurt, "
        # Hospital side, separate from the police status: alerts sent and how many hospitals received them
        "(SELECT count(*) FROM hospital_alerts ha WHERE ha.accident_id = a.accident_id), "
        "(SELECT count(*) FROM hospital_alerts ha WHERE ha.accident_id = a.accident_id "
        " AND ha.acknowledged_at IS NOT NULL), "
        "(SELECT string_agg(h.name, ', ' ORDER BY h.name) FROM hospital_alerts ha "
        " JOIN hospitals h USING (hospital_id) WHERE ha.accident_id = a.accident_id) "
        "FROM accidents a JOIN districts d USING (district_id) JOIN provinces p USING (province_id) "
        "WHERE (NOT CAST(:mine AS BOOLEAN) OR a.reported_by_user_id = :uid) "
        "ORDER BY a.accident_id DESC LIMIT 20",
        mine=only_mine,
        uid=g.user["user_id"],
    )
    rows = [[r[0], r[1].astimezone(ICT), *r[2:]] for r in rows]
    return render_template("reports.html", rows=rows, only_mine=only_mine)


@app.get("/accident/<int:accident_id>")
@login_required("POLICE", "ADMIN", "HOSPITAL", "REPORTER")
def accident_detail(accident_id):
    """Same accident, different view per role: masking in action."""
    con = db()
    role = g.user["role"]
    found = rows_as_dicts(
        con,
        "SELECT a.accident_id, a.occurred_at, a.main_cause, a.weather, a.light_condition, a.status, "
        "a.latitude, a.longitude, a.reported_by_user_id, a.is_quick_report, a.people_hurt, a.location_note, "
        "a.quick_note, p.name || ' - ' || d.name AS place, r.road_code, "
        "rep.full_name AS reporter_name, rep.phone AS reporter_phone, rep.reporter_type "
        "FROM accidents a JOIN districts d USING (district_id) JOIN provinces p USING (province_id) "
        "LEFT JOIN roads r USING (road_id) JOIN reporters rep USING (reporter_id) WHERE a.accident_id = :id",
        id=accident_id,
    )
    if not found:
        abort(404)
    accident = found[0]
    if role == "REPORTER" and accident["reported_by_user_id"] != g.user["user_id"]:
        abort(403)
    if role == "HOSPITAL" and not con.run(
        "SELECT 1 FROM hospital_alerts WHERE accident_id = :a AND hospital_id = :h",
        a=accident_id,
        h=g.user["hospital_id"],
    ):
        abort(403)

    vehicles = rows_as_dicts(
        con, "SELECT vehicle_type, plate_number FROM vehicles WHERE accident_id = :id ORDER BY vehicle_id", id=accident_id
    )
    victims = rows_as_dicts(
        con,
        "SELECT v.full_name, v.age, v.sex, v.road_user_role, v.helmet_worn, v.severity, h.name AS hospital, "
        "v.hospital_id FROM victims v LEFT JOIN hospitals h USING (hospital_id) WHERE v.accident_id = :id "
        "ORDER BY v.victim_id",
        id=accident_id,
    )
    alerts = rows_as_dicts(
        con,
        "SELECT h.name AS hospital, ha.hospital_id, ha.injured_count, ha.sent_at, ha.acknowledged_at "
        "FROM hospital_alerts ha JOIN hospitals h USING (hospital_id) WHERE ha.accident_id = :id ORDER BY h.name",
        id=accident_id,
    )
    for alert in alerts:
        alert["sent_at"] = alert["sent_at"].astimezone(ICT)
        if alert["acknowledged_at"]:
            alert["acknowledged_at"] = alert["acknowledged_at"].astimezone(ICT)
    full_view = role in ("POLICE", "ADMIN")
    if not full_view:
        # Hospitals and reporters never see plates or the reporter's phone; names are masked.
        accident["reporter_phone"] = mask_phone(accident["reporter_phone"])
        accident["latitude"] = accident["longitude"] = None
        accident["location_note"] = accident["quick_note"] = None  # free text may name people
        for v in vehicles:
            v["plate_number"] = "hidden" if v["plate_number"] else None
        for v in victims:
            v["full_name"] = mask_name(v["full_name"])
        if role == "HOSPITAL":
            victims = [v for v in victims if v["hospital_id"] == g.user["hospital_id"]]
            alerts = [x for x in alerts if x["hospital_id"] == g.user["hospital_id"]]
    accident["occurred_at"] = accident["occurred_at"].astimezone(ICT)
    return render_template(
        "accident.html",
        a=accident,
        vehicles=vehicles,
        victims=victims,
        full_view=full_view,
        people_hurt=PEOPLE_HURT,
        alerts=alerts,
        next_status=STATUS_ACTIONS.get(accident["status"], {}) if role in CAN_SEE_ALL_REPORTS else {},
    )


@app.post("/accident/<int:accident_id>/status")
@login_required(*CAN_SEE_ALL_REPORTS)
def change_accident_status(accident_id):
    """Police and admin move a report along: REPORTED -> CONFIRMED -> CLOSED (or reopen)."""
    new_status = request.form.get("status", "")
    con = db()
    found = con.run("SELECT status FROM accidents WHERE accident_id = :a", a=accident_id)
    if not found:
        abort(404)
    old_status = found[0][0]
    if new_status not in STATUS_ACTIONS.get(old_status, {}):
        abort(400, f"A {old_status.lower()} report cannot be changed to {new_status.lower() or 'that'}.")
    con.run(
        "UPDATE accidents SET status = :s, updated_at = NOW() WHERE accident_id = :a AND status = :old",
        s=new_status,
        a=accident_id,
        old=old_status,
    )
    audit(g.user["username"], "REPORT_STATUS", f"accident {accident_id}: {old_status} -> {new_status}")
    flash(f"Report #{accident_id} is now {new_status.lower()}.")
    return redirect(url_for("accident_detail", accident_id=accident_id))


# ---------- Hospital ----------
@app.get("/hospital")
@login_required("HOSPITAL")
def hospital_alerts():
    alerts = rows_as_dicts(
        db(),
        "SELECT ha.alert_id, ha.accident_id, ha.injured_count, ha.sent_at, ha.acknowledged_at, "
        "p.name || ' - ' || d.name AS place, a.main_cause "
        "FROM hospital_alerts ha JOIN accidents a USING (accident_id) JOIN districts d USING (district_id) "
        "JOIN provinces p USING (province_id) WHERE ha.hospital_id = :h ORDER BY ha.sent_at DESC LIMIT 30",
        h=g.user["hospital_id"],
    )
    for alert in alerts:
        alert["sent_at"] = alert["sent_at"].astimezone(ICT)
    return render_template("hospital.html", alerts=alerts)


@app.post("/hospital/alerts/<int:alert_id>/ack")
@login_required("HOSPITAL")
def acknowledge_alert(alert_id):
    db().run(
        "UPDATE hospital_alerts SET acknowledged_at = NOW() "
        "WHERE alert_id = :id AND hospital_id = :h AND acknowledged_at IS NULL",
        id=alert_id,
        h=g.user["hospital_id"],
    )
    return redirect(url_for("hospital_alerts"))


# ---------- Statistics (from the warehouse; no personal data exists there) ----------
@app.get("/stats")
@login_required(*CAN_SEE_STATS)
def statistics():
    dw = connect("road_dw")
    try:
        by_province = dw.run(
            "SELECT province_name, count(*), sum(death_count), sum(serious_count) FROM v_accidents "
            "GROUP BY 1 ORDER BY 3 DESC"
        )
        by_cause = dw.run(
            "SELECT main_cause, count(*), sum(death_count) FROM v_accidents GROUP BY 1 ORDER BY 2 DESC"
        )
        helmets = dw.run(
            "SELECT helmet_status, count(*), sum(is_fatal) FROM v_victims WHERE vehicle_type = 'MOTORBIKE' "
            "AND helmet_status IN ('WORN', 'NOT_WORN') GROUP BY 1 ORDER BY 1"
        )
        by_period = dw.run(
            "SELECT period, count(*), sum(death_count) FROM v_accidents GROUP BY 1 "
            "ORDER BY array_position(ARRAY['MORNING','AFTERNOON','EVENING','NIGHT']::varchar[], period)"
        )
        last_run = dw.run("SELECT max(finished_at) FROM etl_audit WHERE status = 'SUCCESS'")[0][0]
    finally:
        dw.close()
    return render_template(
        "stats.html",
        by_province=by_province,
        by_cause=by_cause,
        helmets=helmets,
        by_period=by_period,
        last_run=last_run.astimezone(ICT) if last_run else None,
    )


if __name__ == "__main__":
    if not ENV.get("ROAD_APP_PASSWORD"):
        raise SystemExit("ROAD_APP_PASSWORD is missing in .env")
    if len(ENV.get("FLASK_SECRET_KEY", "")) < 32:
        raise SystemExit("FLASK_SECRET_KEY is missing in .env (see the setup steps).")
    missing = sorted(key for key in ORG_CODE_KEYS.values() if not ENV.get(key))
    if missing:
        print("Note: no code set in .env for", ", ".join(missing), "- registration for those roles is closed.")
    app.run(host="127.0.0.1", port=5000, debug=False)
