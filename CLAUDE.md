# CLAUDE.md: DE_Road_Accident

Read this file before doing anything in this project. It records what was built so far,
why each decision was made, how the student works, and the teacher's reference project
that this project should follow.

---

## 1. What this project is

**DE_Road_Accident** is a student data engineering project (Year 3 Term 1, Data Engineering,
Week 7 "Advanced Data Warehousing"). It is a **road accident real-time reporting system for
Cambodia**:

- Reporters (police, ambulance crews, citizens) submit accident reports in a web form.
- Hospitals get an alert when injured people are sent to them.
- A star-schema warehouse answers analysis questions (dangerous provinces, causes, time of day,
  helmets, holidays such as Khmer New Year).
- Each role sees a different view of the same data (police: full; hospital: masked names;
  journalist/analyst: statistics only).

Real problem behind it: road accidents are a leading cause of death and injury in Cambodia
(National Police reported at least 1,307 deaths in January to October 2026). All data in this
project is **fake**; never load real victims' data.

**Goal now:** make this project follow the structure and quality of the teacher's reference
project, the **Digital Loan Portal** (section 6).

GitHub: https://github.com/leangsivming5-max/LEANG_Sivming_Road_Accident (branch `main`)

---

## 2. How to work with this student (important)

- **One step at a time.** Give one command or one small group of related commands, then wait
  for the output before the next step. The student asked for this many times ("step by step").
- Be concise. Tables work well for technical comparisons.
- The student uses **Windows + PowerShell 5.1** (not bash). Give PowerShell commands.
- Always say what the expected output is (a "check"), so the student can confirm success.
- Explain *why* briefly when introducing a new tool or command.
- When the student pastes several lines at once, interactive prompts get skipped (an empty
  answer). For scripts that ask questions, give the command **alone**.
- Never print, log or commit passwords. Never ask the student to paste a password.
- The student's own choices win (example: they chose an 8-character minimum password with a
  number for app users). Explain risks once, then follow their choice.

---

## 3. Environment

| Item | Value |
|---|---|
| OS / shell | Windows, PowerShell 5.1 |
| Project folder | `D:\Y3-Term1\Data_Engineering\DE_Road_Accident` |
| Teacher's lab (reference) | `D:\Y3-Term1\Data_Engineering\W07` (repo files are directly in `W07`) |
| Python | 3.15.1, virtual environment in `.venv` |
| Activate venv | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` then `.\.venv\Scripts\Activate.ps1` |
| Docker | Docker Desktop (must show "Engine running") |
| Editor | VS Code |
| Git user | `leangsivming5-max` |

Other containers often run on the same PC: the teacher's lab (`dlp-*`, 9 containers, ports
5432-5434, 8443, 8123, 8083, 8088, 8025, 29092) and Airflow (`airflow-*`). Airflow is not
needed; stopping it frees memory:
`docker stop airflow-airflow-worker-1 airflow-airflow-apiserver-1 airflow-airflow-scheduler-1 airflow-airflow-triggerer-1 airflow-airflow-dag-processor-1 airflow-redis-1`

Two PostgreSQL services are also installed on Windows (`postgresql-x64-17`, `postgresql-x64-18`).
They were set to **Stopped / Manual** because they blocked ports 5432/5433. Do not start them
while the lab runs.

---

## 4. Current project state

### 4.1 Files

```
DE_Road_Accident/
├─ .env                    # NOT in Git. ROAD_APP_PASSWORD='...', FLASK_SECRET_KEY=...
├─ .env.example
├─ CLAUDE.md               # this file (project memory for Claude Code)
├─ README.md               # setup and usage guide (8 numbered steps)
├─ requirements.txt        # Flask 3.1.3, Werkzeug 3.1.9, pg8000 1.31.8
├─ .gitignore              # .env, .venv/, __pycache__/, *.pyc, psw/, data/
├─ docker-compose.yml      # one service: road-postgres (postgres:17), port 127.0.0.1:5440
│                          # road_dw is NOT created by Docker: createdb + 02_warehouse_schema.sql by hand
├─ app/
│  ├─ app.py               # Flask web app: accounts, roles, report form, hospital alerts, stats
│  ├─ security.py          # password rules, hashing (werkzeug scrypt), mask_name, mask_phone
│  ├─ create_admin.py      # creates the first ADMIN (asks for the password, hidden)
│  ├─ static/css/app.css   # design system (tokens, layout, components, animations, responsive)
│  ├─ static/js/app.js     # progressive enhancement only; every page works without JS
│  └─ templates/           # 12 page templates + _ui.html (icon sprite + macros: icon, avatar,
│                          # page_head, pw_field, pw_rules). base.html = sidebar shell when signed
│                          # in, split "auth" layout for login/register ({% set auth_layout = true %})
├─ database/
│  ├─ 01_oltp_schema.sql        # OLTP tables + reference data (5 provinces, 12 districts, 7 roads, 6 hospitals)
│  ├─ 02_warehouse_schema.sql   # star schema in road_dw + views v_accidents, v_victims
│  ├─ 03_users_and_roles.sql    # app_users, auth_audit, accidents.reported_by_user_id
│  └─ 04_quick_reports.sql      # accidents.is_quick_report, people_hurt, location_note, quick_note
├─ etl/run_etl.py          # road_oltp -> road_dw, full reload of facts in one transaction
├─ scripts/generate_fake_data.py  # fake history -> data/seed_data.sql (seed 42)
├─ data/                   # NOT in Git (generated)
└─ psw/                    # NOT in Git (student's private password notes)
```

### 4.2 Databases (container `road-postgres`, port 5440, user `road_app`)

**`road_oltp`** (entering data). Tables: `provinces`, `districts`, `roads`, `reporters`,
`hospitals`, `accidents`, `vehicles`, `victims`, `hospital_alerts`, `app_users`, `auth_audit`.
CHECK constraints hold the allowed values (causes, weather, DAY/NIGHT, status
REPORTED/CONFIRMED/CLOSED, vehicle types, roles DRIVER/PASSENGER/PEDESTRIAN, severity
MINOR/SERIOUS/FATAL). Data: 2,000 fake accidents (ids 1-2000) + real test reports (2001+).

**`road_dw`** (analysis, star schema). No names, phones or plates are stored here.

| Table | Grain / purpose |
|---|---|
| `fact_accident` | one accident: vehicle/victim/death/serious/minor/motorbike counts |
| `fact_victim` | one victim: is_fatal, went_to_hospital |
| `dim_date` | YYYYMMDD key, holiday_name (Khmer New Year, Pchum Ben, Water Festival - approximate windows), season WET/DRY |
| `dim_time_of_day` | hour 0-23, period MORNING/AFTERNOON/EVENING/NIGHT, DAY/NIGHT |
| `dim_location` | district -> province (SCD Type 1) |
| `dim_road` | road_key = road_id, 0 = unknown |
| `dim_conditions` | junk dimension: main_cause x weather |
| `dim_victim_profile` | age_group, sex, role, vehicle_type, helmet_status, severity |
| `etl_audit` | one row per ETL run (SUCCESS/FAILED) |

### 4.3 Phase status

| Phase | Status |
|---|---|
| 1. ER design of OLTP | Done |
| 2. Own PostgreSQL + `road_oltp` | Done |
| 3. Fake history (2,000 accidents) | Done |
| 4. Report form + automatic hospital alerts | Done |
| 5. Star schema `road_dw` + ETL | Done (ETL about 25 s on Windows) |
| 6. Accounts, roles, password rules, masking | **Code done and pushed (9b5dd89, hardening cd907c6, simpler password rule 75b858d); `03_users_and_roles.sql` applied; `FLASK_SECRET_KEY` set; admin account `admin` created.** In progress: testing roles (only `admin` exists so far; the first `nurse1` attempt was blocked by the old username rule). Next: register `nurse1` (Hospital staff, Calmette Hospital) in a private window, approve as admin, submit a report sending an injured victim to Calmette, compare the accident page as nurse (masked) vs. police/admin (full), check a journalist sees statistics only. Then commit. |
| 7+ | See the roadmap in section 7 |

### 4.4 Everyday commands (PowerShell, from the project folder)

```powershell
docker compose up -d                       # start road-postgres
.\.venv\Scripts\Activate.ps1               # after Set-ExecutionPolicy -Scope Process Bypass
python app\app.py                          # web app at http://localhost:5000 (Ctrl+C to stop)
python etl\run_etl.py                      # refresh the warehouse
docker exec road-postgres psql -U road_app -d road_oltp -c "SELECT count(*) FROM accidents"
docker exec road-postgres psql -U road_app -d road_dw -c "SELECT * FROM etl_audit ORDER BY run_id DESC LIMIT 5"
git add . ; git commit -m "..." ; git push
```

---

## 5. Decisions made (and why)

| Decision | Why |
|---|---|
| Own PostgreSQL container `road-postgres` on port **5440**, not the lab server | The lab server enforces its password policy (14+ chars, mixed) through `credcheck`; the student wanted their own rules. Also keeps the project independent of the lab. |
| Database password chosen by the student, written to `.env` with a hidden prompt | The student wanted to choose their own. The value ends with `$`, so `.env` wraps it in **single quotes** (Docker reads `$` as a variable otherwise). |
| **Flask + pg8000** (not FastAPI/psycopg like the teacher) | Python 3.15 is new; pure-Python packages install without compiling. Can be revisited. |
| App-user password rule: **only 2 rules: 8+ characters and at least one number** (common-password list, username check and max length removed on 2026-12-12); lock 15 min after 5 failures; scrypt hashing | Student's choice, made explicitly. Risk explained once: weak passwords like `password1` are now accepted; the lockout is the remaining protection. Do not re-add the blocklist unless the student asks. |
| **Self sign-up + admin approval** | Nobody can make themselves Police or Hospital and see victims' names. |
| **Organization join codes** (added 2026-12-16): police, ambulance, hospital, journalist, analyst must type their org's code on Register; citizens need none. Codes in `.env` as `ORG_CODE_POLICE/AMBULANCE/HOSPITAL/JOURNALIST/ANALYST` (single-quoted); empty = registration closed for that role. Each person still has a personal password; admin approval still required | Student's choice; chosen over one shared sign-in password per role, which would break per-person audit. Wrong codes logged as `REGISTER_BAD_CODE`. One hospital code for all hospitals. |
| **Quick report without an account** (added 2026-12-17): `/quick-report`, linked from the sign-in page. Required: phone (8-15 digits), district, GPS *or* a landmark, "is anyone hurt?". Optional: name, time (empty = now), cause (default OTHER), weather, note. Saved as CITIZEN reporter, `reported_by_user_id` NULL, `is_quick_report` TRUE, shown as "Quick" to police. Limit 3 per IP per 10 min (counted in `auth_audit` QUICK_REPORT). Landmark and note hidden from masked views | Student's choice: citizens in a hurry will not sign in. Phone lets police call back and verify; the rate limit and phone are the protection against fake reports. Citizen registration stays optional (to see own reports) |
| Roles: REPORTER, POLICE, HOSPITAL, JOURNALIST, ANALYST, ADMIN | Each receiver of accident data needs a different view (governance + least privilege). |
| Masking: hospital and reporter see `S** D***`, plates hidden, reporter phone `******678`, no GPS; police/admin see everything; journalist/analyst only aggregates from `road_dw` | Matches the lecture on role-based access, masking and aggregation. |
| CSRF token on every POST (constant-time compare); same login error and same timing for unknown user and wrong password (dummy hash check); password change signs out other sessions (password stamp in session); `?next=` only to local paths; `auth_audit` log | Basic web security and audit trail. |
| Fake data via a generator, real data via the form | The warehouse needs history to analyse; one person cannot type hundreds of reports. **Never re-run the generator after real reports exist: it TRUNCATEs accidents.** |
| Warehouse keeps no personal data | Privacy by design. |
| **UI redesign (2026-12-16)**: one CSS file + one vanilla JS file, no libraries/CDN/web fonts; inline SVG icons; rose-to-orange brand gradient on a navy sidebar; single-hue bar charts with a "Show as table" fallback; `prefers-reduced-motion` respected; bump `ASSET_VERSION` in app.py after changing static files | Works offline on the student's PC, nothing to install, no external requests. All form field names, routes and queries unchanged; only display helpers added to app.py (nav badge counts, 400/404/500 pages, ICT times on Users page). |
| ETL = full reload of facts in one transaction | Simple and always correct for about 2,000 rows. The teacher uses incremental ETL (section 7). |
| Generated data and password notes are not in Git (`data/`, `psw/`) | Secrets and reproducible files stay local. |

Known gaps to keep in mind:
- The fake data does not make "no helmet" more deadly (both about 30%). Adjusting the
  generator requires regenerating history, which deletes real test reports.
- No data quality check stops a Phnom Penh accident sending victims to Battambang hospital.
- Holiday dates are approximate (lunar calendar holidays move each year).

---

## 6. The teacher's reference project: Digital Loan Portal

Local copy: `D:\Y3-Term1\Data_Engineering\W07` (same code as
https://github.com/ChanthanDINA/week07_advance_data_warehouse_cdc_lab and
https://github.com/ChanthanDINA/loan-data-warehouse-cdc-hybrid). The student set it up fully
on Day 1 (all 13 steps of `docs/STUDENT-SETUP.md`). **Read files there when you need a
pattern to copy; do not modify the lab.**

### 6.1 Architecture

```
Browser -> Portal (FastAPI, HTTPS :8443)
             |
   PostgreSQL 17 (OLTP) - 1 primary + 2 standbys (synchronous quorum)
       |            |
       |            +- Debezium 3.2 -> Kafka 3.9 (TLS) -> CDC consumer -> ClickHouse cdc_events (raw)
       +- Python ETL (batch, incremental) ---------------> ClickHouse dim_* / fact_* (star schema)
```

### 6.2 Repository layout (pattern to follow)

| Folder / file | Contents |
|---|---|
| `app/` | `main.py` (FastAPI), `pii.py` (AES-256-GCM encryption + HMAC), `loan_policy.py` (business rules, maker-checker), `portfolio_analytics.py`, `cdc_monitor.py`, `activity_alerts.py`, `serve.py`, `Dockerfile`, `requirements.txt`, `static/` (HTML/CSS/JS) |
| `database/` | `oltp_schema.sql`, `identity_management_setup.sql`, CDC SQL (`cdc_postgres_wal_settings.sql`, `cdc_replication_setup.sql`, `cdc_demo_setup.sql`), `password_policy/` (credcheck image, apply/rotate/test scripts), `cluster/` (3-node cluster scripts) |
| `etl/run_etl.py` | Incremental ETL with **watermarks** (`etl_watermarks`) + `ETL_OVERLAP_SECONDS` re-read window, SCD Type 2 customers, `etl_audit` |
| `warehouse/` | `dw_schema.sql` (ClickHouse, `ReplacingMergeTree`, partition by month, `SummingMergeTree` monthly summary), `analytical_queries.sql`, `cdc/cdc_raw_schema.sql` |
| `cdc/` | `connect/` (Debezium config + secrets example), `consumer/` (Kafka -> ClickHouse, Dockerfile), `kafka/topic-configuration.sh`, `register-connector.ps1` |
| `security/` | `init.ps1` (local CA, certificates, keys into `.env`), `postgres.ps1` (TLS only + encrypt PII), `clickhouse.ps1` (encrypted disk), `backup.ps1` / `restore.ps1` (encrypted backups) |
| `tests/` | `pytest` tests (`test_pii.py`, `test_loan_policy.py`, `conftest.py`) |
| `docs/` | `SETUP.md`, `STUDENT-SETUP.md`, `SECURITY.md`, `ENCRYPTION.md`, `PASSWORD-POLICY.md`, `POSTGRES-CLUSTER.md`, `SOP-LOAN-PROCESSING.md`, `DEMO.md` |
| root | `README.md`, `docker-compose.yml` (all services), `.env.example`, `.editorconfig`, `.dockerignore`, `pyproject.toml` (ruff + pytest), `requirements-dev.txt`, `VERSION`, `.github/workflows/ci.yml` (ruff check, ruff format --check, pytest, `docker compose config -q`) |

### 6.3 Patterns worth copying

- Everything starts with `docker compose up -d --build`; services bind to `127.0.0.1` except the portal.
- Secrets live in `.env` (generated where possible); `.env.example` documents every variable.
- PII encrypted at rest in PostgreSQL (AES-256-GCM, key in `.env`), HMAC column for lookups.
- TLS on every connection, using a local CA created by `security/init.ps1`.
- Least-privilege database roles: `etl_user` (owner/ETL), `debezium_user` (replication, read),
  `loan_demo_app` (one demo table only), service passwords set `VALID UNTIL 'infinity'`.
- Maker-checker: the person who creates a record cannot approve it; dual approval above a threshold.
- Append-only audit logs; `etl_audit` for every ETL run.
- CDC Control Room page showing each pipeline stage (PostgreSQL, Debezium, Kafka, consumer,
  ClickHouse) and lag.
- Docs written for students: one numbered guide with a check after every step.

---

## 7. Roadmap: make DE_Road_Accident follow the teacher's project

Work in this order, one phase at a time, testing and committing after each.

| # | Phase | What to build | Teacher file to study |
|---|---|---|---|
| 6 | Finish accounts/roles testing | Steps in 4.3, then commit | `app/main.py` (roles) |
| 7 | Data quality rules | Hospital must be in the same province as the accident (or warn); age 0-120; no future dates; check fatal victims have no hospital alert. Document them | `docs/SOP-LOAN-PROCESSING.md` |
| 8 | Containerize the app | `app/Dockerfile`, `.dockerignore`, add `portal` + `etl` services to `docker-compose.yml`; `.editorconfig` and a `.gitattributes` with `*.sh text eol=lf` (prevents the CRLF error below) | `app/Dockerfile`, `docker-compose.yml` |
| 9 | Least-privilege DB roles | Separate PostgreSQL roles: app (read/write OLTP), etl (read OLTP, write DW), analyst (read DW only), debezium (replication). Stop using one superuser `road_app` for everything | `database/cdc_replication_setup.sql`, `identity_management_setup.sql` |
| 10 | CDC (real-time hospital alerts) | `wal_level=logical`, publication on `hospital_alerts`/`accidents`/`victims`, Debezium + Kafka + consumer; a hospital screen that updates live; CDC status page | `cdc/`, `database/cdc_*.sql`, `app/cdc_monitor.py`, `docs/STUDENT-SETUP.md` steps 9 |
| 11 | Better warehouse | Incremental ETL with watermarks + overlap window; an SCD Type 2 dimension (e.g. hospital emergency beds, or road type) with `effective_from/effective_to/is_current`; monthly summary mart; `warehouse/analytical_queries.sql`. Optional: move the warehouse to ClickHouse like the teacher | `etl/run_etl.py`, `warehouse/dw_schema.sql` |
| 12 | Security | Encrypt `victims.full_name`, `reporters.phone`, `vehicles.plate_number` at rest (AES-256-GCM, key in `.env`); TLS; encrypted backups; keep `auth_audit` append-only | `app/pii.py`, `security/*.ps1`, `docs/ENCRYPTION.md` |
| 13 | Tests + CI | `pyproject.toml` (ruff), `tests/` for `security.password_problems`, masking, `parse_report`, holiday/age-group helpers; `.github/workflows/ci.yml` | `tests/`, `pyproject.toml`, `.github/workflows/ci.yml` |
| 14 | Docs | `README.md`, `docs/SETUP.md` (numbered steps with checks), `docs/SECURITY.md`, `docs/SOP-ACCIDENT-REPORTING.md`, `docs/DEMO.md`, and the **governance plan** (data owners/stewards, 3+ data quality rules, sensitivity classification, SCD choice per attribute) | `docs/` |
| 15 | Dashboard + presentation | Charts from `road_dw`, story: problem -> architecture -> roles/masking demo -> CDC demo -> insights | `app/static/js/analytics.js` |
| opt | 3-node cluster | Only if the teacher requires it | `database/cluster/` |

---

## 8. Day 1 log: setting up the teacher's lab (for reference)

Followed `docs/STUDENT-SETUP.md` in `D:\Y3-Term1\Data_Engineering\W07`. Passwords for the
lab are auto-generated in `$HOME\dlp-lab-passwords.txt` (load with
`$pw = Get-Content "$HOME\dlp-lab-passwords.txt" -Raw | ConvertFrom-StringData`).

| Step | Result / problem and fix |
|---|---|
| Docker Desktop | Already installed (4.97). Use PowerShell (prompt starts with `PS`), not cmd. |
| Port 5432 blocked | Windows services `postgresql-x64-17/18` held 5432/5433. Fixed in an Administrator PowerShell: `Stop-Service` + `Set-Service -StartupType Manual`. |
| Password policy | `apply.ps1` worked, but `cluster.ps1 -Action enable` said "Apply the password policy first". Fix: add `COMPOSE_FILE=C:\DataEngineering\postgres-cluster\compose.yaml;<project>\database\password_policy\compose.policy.yaml` to `C:\DataEngineering\postgres-cluster\.env`. |
| Postgres admin password | First set by mistake to the literal placeholder; replaced with the generated password from the password file (`ALTER ROLE postgres ...`). |
| Step 9a Kafka topics | `set: pipefail` error: Git on Windows converted `topic-configuration.sh` to CRLF. Fix: rewrite the file with LF line endings. |
| Steps 10-11 | TLS, encrypted ClickHouse disk, CA trusted in Windows, ETL OK. |
| Step 12 cluster | `No problems.`; `-Action test` showed 1 FAIL "Replication needs a password": `cluster.ps1` only changes `host ... replication ... trust` lines, but `postgres.ps1` (step 10b, run earlier) renamed them to `hostssl`, so lines 125-126 stay `trust`. Reported to the teacher; not fixed locally. |
| Step 13 | Loans, analytics, CDC Control Room (5 stages working, about 1.3 s delay), live demo, Kafka UI all passed. |
| Portal account locked | 3 wrong passwords. Unlocked with `UPDATE app_users SET failed_login_attempts = 0, locked_until = NULL WHERE username = 'platform_admin'`; password reset through Mailpit after setting `email = 'admin@lab.local'`. |
| Maker-checker | `platform_admin` cannot approve loans it created (by design); create a Credit Manager user to approve. |

---

## 9. Day 1-2 log: building DE_Road_Accident

1. Chose the problem from a list of real Cambodian problems (microfinance debt, road accidents,
   dengue, crop prices, flooding). Picked road accidents with real-time reporting to hospitals,
   police and journalists.
2. Designed 9 OLTP tables (ER diagram) and wrote `01_oltp_schema.sql` (tested twice).
3. Created `road-postgres` with `docker-compose.yml`; `.env` with the student's own password.
   Windows dropped the leading dot when downloading `.env.example` / `.gitignore`; renamed them.
4. Created `.venv`; wrote `scripts/generate_fake_data.py` (standard library only; night 58%,
   speeding about 51%, motorbikes 65%, helmets 45% worn, more crashes on holidays, more rain in
   the wet season). Loaded 2,000 accidents, 3,475 victims, 1,635 hospital alerts.
5. Student pointed out that real data must come from reporters: kept both (form for live
   reports, generator for history).
6. Built the Flask report form; report #2001 saved; #2002 sent an alert to a hospital.
7. Designed and built the star schema (`road_dw`) and ETL; 2,002 accidents and 3,477 victims
   loaded. Example finding: Khmer New Year 7.1 accidents/day vs 2.78 on normal days.
8. First Git commit and push (secrets and `data/` excluded via `.gitignore`; Git email fixed
   from a typo).
9. Phase 6: accounts and roles. Tested on a copy: weak passwords rejected, pending accounts
   cannot sign in, hospital sees masked names, police sees full details, journalist gets 403 on
   reports and only statistics, 5 wrong passwords lock the account, only hashes stored.
10. Day 2: verified state (Docker had to be started; `app/app.py` showed as modified only
    because of CRLF line endings, restored with `git checkout -- app/app.py`), confirmed
    `app_users` exists, created the admin with `python app\create_admin.py`, started the app.

---

10. Day 3 (2026-12-12), with Claude Code in VS Code:
    - The `app/app.py` change was real this time (security hardening), not CRLF; committed as cd907c6.
    - Added `README.md` (setup steps 1-8, roles table, data model, troubleshooting) and
      `requirements.txt`; pushed (bb9a6e9).
    - Ran the app at http://localhost:5000 (Docker healthy, 2,002 accidents in both databases).
    - Student relaxed the password rule to 8+ characters with a number; pushed (75b858d).
    - Saved this file as `CLAUDE.md` in the project root so every Claude Code session reads it.

## 10. Windows pitfalls already met

| Pitfall | Fix |
|---|---|
| Downloaded files renamed `app (1).py`, `base (1).html` | Rename to the real name before copying into the project |
| Leading dot dropped (`env.example`, `gitignore`) | `Rename-Item .\env.example .env.example` |
| `.sh` files get CRLF and fail in Linux containers | Convert to LF; add `.gitattributes` with `*.sh text eol=lf` |
| Git shows a file modified but `git diff` is empty | Only line endings changed; `git checkout -- <file>` |
| `$` in a `.env` value | Wrap the value in single quotes |
| Pasting several lines skips interactive prompts | Run scripts that ask questions alone |
| `Activate.ps1` blocked | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first |
| Docker commands fail "failed to connect to the docker API" | Open Docker Desktop and wait for "Engine running" |
| ETL takes about 25 s | Normal: one round trip per row through Docker networking on Windows |

## 11. Rules for any agent working here

- Do not commit `.env`, `psw/`, `data/`, `.venv/`, keys or certificates. Check `git status` before every commit.
- Do not run `scripts/generate_fake_data.py` once real reports exist (it truncates accident data).
- Do not change the teacher's lab in `W07` or its containers (`dlp-*`); read it for patterns only.
- Do not use `docker compose down -v` (deletes the database volume).
- Keep personal data out of `road_dw`.
- Keep all SQL scripts re-runnable (`IF NOT EXISTS`, `ON CONFLICT`).
- Test changes before handing them over, then give the student one step at a time with a check.
