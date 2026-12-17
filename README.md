# Road Accident Reporting (Cambodia)

A data engineering project that follows a road accident from the first report to the statistics:

1. **Report**: police, ambulance crews and citizens submit accidents through a web form.
2. **Alert**: hospitals get an alert when injured people are on their way.
3. **Store**: reports are saved in an operational database (`road_oltp`, PostgreSQL).
4. **ETL**: a Python job loads the reports into a star-schema warehouse (`road_dw`).
5. **Analyse**: journalists and analysts see statistics from the warehouse only. These are counts, with no names, phone numbers or plate numbers.

Every account signs in with its own password. What each person can see depends on their role, and personal data is masked for roles that do not need it.

> All accident data in this project is **fake**, created by `scripts/generate_fake_data.py`.

---

## Project structure

```
DE_Road_Accident/
├── docker-compose.yml           PostgreSQL 17 in Docker (port 5440)
├── .env.example                 Template for your secrets (copy to .env)
├── requirements.txt             Python packages
├── database/
│   ├── 01_oltp_schema.sql       Operational tables + reference data (provinces, roads, hospitals)
│   ├── 02_warehouse_schema.sql  Star schema: dimensions, facts, views, etl_audit
│   ├── 03_users_and_roles.sql   User accounts, roles and sign-in audit log
│   └── 04_quick_reports.sql     Columns for quick reports sent without an account
├── scripts/
│   └── generate_fake_data.py    Writes data/seed_data.sql with fake accidents
├── etl/
│   └── run_etl.py               road_oltp  ->  road_dw
└── app/
    ├── app.py                   Flask web app (report form, alerts, stats, admin)
    ├── security.py              Password rules, hashing, masking
    ├── create_admin.py          Creates the first admin account
    └── templates/               HTML pages
```

## Requirements

- [Docker Desktop](https://www.docker.com/products/docker-desktop/)
- Python 3.10 or newer
- Windows PowerShell (the commands below use PowerShell; on macOS/Linux use the equivalent shell commands)

---

## Setup (first time)

Run every command from the project folder.

### 1. Create your `.env` file

```powershell
Copy-Item .env.example .env
python -c "import secrets; print(secrets.token_hex(32))"
```

Open `.env` and set:

- `ROAD_APP_PASSWORD`: a strong password of your choice for the database.
- `FLASK_SECRET_KEY`: the 64-character value printed by the command above.
- `ORG_CODE_POLICE`, `ORG_CODE_AMBULANCE`, `ORG_CODE_HOSPITAL`, `ORG_CODE_JOURNALIST`, `ORG_CODE_ANALYST`:
  one join code per organization (see [Accounts](#accounts)). Put each in single quotes if it contains `$`.
  Leave a code empty to close registration for that role.

`.env` is listed in `.gitignore`. **Never commit it.**

### 2. Start PostgreSQL

```powershell
docker compose up -d
docker compose ps        # wait until road-postgres shows "healthy"
```

On the first start, Docker creates the `road_oltp` database and runs `01_oltp_schema.sql`, `03_users_and_roles.sql` and `04_quick_reports.sql` automatically.

Already have the database from before? Add the quick report columns once (safe to run again):

```powershell
Get-Content database/04_quick_reports.sql -Raw | docker exec -i road-postgres psql -U road_app -d road_oltp -v ON_ERROR_STOP=1 -q
```

### 3. Create the warehouse database

```powershell
docker exec road-postgres createdb -U road_app road_dw
Get-Content database/02_warehouse_schema.sql -Raw | docker exec -i road-postgres psql -U road_app -d road_dw -v ON_ERROR_STOP=1 -q
```

### 4. Create the Python environment

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

### 5. Load fake accident data

```powershell
python scripts/generate_fake_data.py --accidents 2000
Get-Content data/seed_data.sql -Raw | docker exec -i road-postgres psql -U road_app -d road_oltp -v ON_ERROR_STOP=1 -q
```

Options: `--accidents N`, `--seed N` (same seed gives the same data), `--start YYYY-MM-DD`, `--end YYYY-MM-DD`.
Running it again **replaces** all accident data. Reference tables and user accounts are kept.

### 6. Run the ETL

```powershell
python etl\run_etl.py
```

It prints the number of rows loaded into `fact_accident` and `fact_victim`. Run it again whenever you want the statistics page to show new reports. Each run is recorded in `etl_audit`.

### 7. Create the first admin

```powershell
python app\create_admin.py
```

Enter a username, full name, phone and password. The password is not shown while you type.

### 8. Start the web app

```powershell
python app\app.py
```

Open **http://localhost:5000** and sign in as the admin.

---

## Using the app

### Quick report (no account)

Citizens in a hurry do not need to register. On the sign-in page they click **Report an accident now**
(`/quick-report`) and give:

- **Required:** phone number, district, and the place (GPS button, or a landmark), and whether anyone is hurt.
- **Optional:** name, time (empty = now), cause, weather, short description.

The report is saved with status `REPORTED` and marked **Quick** in the police list, so police can call the
reporter back and check it. To stop floods of fake reports, one device can send at most 3 quick reports
in 10 minutes. Citizens who want to follow their own reports can still register.

### Accounts

1. A new user opens **Register**, chooses their own password and the role they need.
   Everyone except citizen reporters must also type their **organization code** (from `.env`),
   which the organization gives to its own staff. A wrong code is logged in `auth_audit` as `REGISTER_BAD_CODE`.
2. The admin opens **Users** and checks the person really holds that role, for example by calling their hospital or police station. Then the admin clicks **Approve** or **Reject**.
3. The user can now sign in.

Password rules: at least 8 characters, including at least one number.
After 5 wrong passwords the account is locked for 15 minutes. The admin can unlock it.

### Roles

| Role | Can do | Personal data |
|---|---|---|
| **Reporter** (citizen / ambulance) | Submit reports, see their own reports | Names masked (`S** D***`), plates hidden |
| **Police** | Submit reports, see every report, see statistics | Full details |
| **Hospital** | See alerts for their own hospital, mark them received | Names masked, only their own patients |
| **Journalist** | See statistics only | None: counts only |
| **Analyst** | See statistics only | None: counts only |
| **Admin** | Approve accounts, plus everything above | Full details |

### Daily flow

1. A reporter or police officer submits **New report**: time, district, cause, vehicles and victims.
2. Each hospital that receives injured people gets an alert on its **Alerts** page.
3. Police or admin open the report and set its status: **Confirm** (checked, it is real), **Close**
   (case finished, or fake/duplicate) or **Reopen** a closed report. Each change is logged in `auth_audit` (`REPORT_STATUS`).
4. Run `python etl\run_etl.py` to refresh the warehouse.
5. **Statistics** shows accidents and deaths by province, cause, time of day and helmet use.

---

## Data model

**`road_oltp`** (operational, normalised):
`provinces`, `districts`, `roads`, `hospitals`, `reporters`, `accidents`, `vehicles`, `victims`, `hospital_alerts`, `app_users`, `auth_audit`

**`road_dw`** (star schema, no personal data):

- Dimensions: `dim_date` (with holidays and wet/dry season), `dim_time_of_day`, `dim_location`, `dim_road`, `dim_conditions`, `dim_victim_profile`
- Facts: `fact_accident` (one row per accident), `fact_victim` (one row per victim)
- Views: `v_accidents`, `v_victims` (used by the statistics page)
- `etl_audit`: one row per ETL run

The ETL rebuilds the fact tables inside one transaction, so the warehouse is never half-loaded. Dimensions are updated in place (SCD Type 1).

---

## Security features

- Passwords are stored only as salted scrypt hashes.
- Names, phone numbers and plates never reach the warehouse.
- Data is masked by role (see the roles table).
- Every form has a CSRF token.
- Accounts lock after 5 wrong passwords. A sign-in with an unknown username takes as long as one with a wrong password, so timing does not reveal which usernames exist.
- A new session starts at each sign-in, and changing your password signs out your other sessions.
- Every sign-in and account change is logged in `auth_audit`.
- The database listens only on `127.0.0.1:5440`, and the app runs on `127.0.0.1:5000`.

---

## Troubleshooting

| Problem | Fix |
|---|---|
| `ROAD_APP_PASSWORD is missing in .env` | Create `.env` (step 1). |
| `FLASK_SECRET_KEY is missing in .env` | Put a 64-character hex value in `.env` (step 1). |
| `database "road_dw" does not exist` | Do step 3. |
| Statistics page is empty or old | Run `python etl\run_etl.py`. |
| "Your account is waiting for admin approval" | The admin must approve it on the **Users** page. |
| Changed `.env` password but the database still uses the old one | The password is set only when the data volume is first created. Run `docker compose down -v` (this **deletes all data**) and repeat the setup. |
| "Form expired" | Reload the page and submit again. |

## Stop / reset

```powershell
docker compose stop          # stop, keep data
docker compose down -v       # remove container AND all data
```
