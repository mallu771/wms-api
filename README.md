# Warehouse Management System: API

Django REST Framework backend. The project overview, design notes, AI usage notes and
end-to-end tests are in the UI repository: **<UI_REPO_URL>**.

## Requirements

- Python **3.13** (developed and tested on 3.13; Django 5.2 also supports 3.10-3.12, which were not tested here)
- SQLite locally. PostgreSQL when hosted (tested locally with PostgreSQL 16).

## Local setup

```bash
python3 -m venv .venv
. .venv/bin/activate              # Windows: .venv\Scripts\activate
pip install -r requirements.txt

# Demo accounts: pick your own disposable passwords (12-128 characters, no whitespace)
export EVAL_ADMIN_USERNAME=demo_admin           EVAL_ADMIN_PASSWORD='<choose>'
export EVAL_AUDITOR_USERNAME=demo_auditor       EVAL_AUDITOR_PASSWORD='<choose>'
export EVAL_TECHNICIAN_USERNAME=demo_technician EVAL_TECHNICIAN_PASSWORD='<choose>'

python manage.py migrate --noinput
python manage.py seed_demo
python manage.py runserver 127.0.0.1:8000 --noreload
```

Readiness check, no sign-in needed: `GET /health/`.

`.env.example` lists every variable. Django does not load `.env` files itself; export them in your shell.

## Seeding

`seed_demo` is safe to run repeatedly and never deletes anything:

| Data | Behaviour on each run |
| --- | --- |
| Three demo accounts | Matched by username. Created, or reset to the password in the environment, given the right role and reactivated. Sessions end only if the password changed. |
| Shuttle `SHUTTLE-01` (idle, 87%) | Created only if there is no shuttle. |
| 16 synthetic pallet stays (12 still in stock) | Added only if the database has **no** pallet records. |

There is no reset command. For a fresh local database, point `SQLITE_PATH` at a new file.

## Tests

```bash
python manage.py test
# Against PostgreSQL:
DATABASE_URL=postgresql://... DJANGO_SECRET_KEY=test DJANGO_SECURE_SSL_REDIRECT=false python manage.py test
```

Recorded result: **18 passed** on SQLite and on PostgreSQL 16.

## Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `SQLITE_PATH` | `./db.sqlite3` | SQLite file (ignored when `DATABASE_URL` is set) |
| `DATABASE_URL` | unset | PostgreSQL URL; switches on the hosted security settings |
| `DJANGO_SECRET_KEY` | random per process | Required with `DATABASE_URL` |
| `DJANGO_ALLOWED_HOSTS` | `127.0.0.1,localhost` | Comma separated |
| `CORS_ALLOWED_ORIGINS` | local Vite URLs | Exact UI origins, comma separated |
| `WAREHOUSE_TIME_ZONE` | `Asia/Kolkata` | Day boundary for the history chart |
| `AUTH_TOKEN_TTL_HOURS` | `12` | Session lifetime |
| `DJANGO_DEBUG` | `false` | Keep false when hosted |
| `DJANGO_SECURE_SSL_REDIRECT` | `true` | Only applies with `DATABASE_URL`; set false only for the PostgreSQL test run |
| `EVAL_{ADMIN,AUDITOR,TECHNICIAN}_{USERNAME,PASSWORD}` | none | Read by `seed_demo` |

## API summary

Send `Authorization: Token <token>` on everything except login and health.

| Method and path | Roles | Notes |
| --- | --- | --- |
| `POST /api/auth/login/` | anyone | Returns token, expiry and user |
| `POST /api/auth/logout/` | any signed in | Deletes this session only |
| `GET /api/auth/me/` | any signed in | |
| `GET /api/warehouse/` | all | 25 locations, pallets, summary |
| `GET /api/shuttle/` | all | |
| `POST /api/pallets/load/` | technician, admin | `pallet_number, barcode, item_name, quantity, location` |
| `POST /api/pallets/unload/` | technician, admin | `location, pallet_id` |
| `GET /api/dashboard/` | auditor, admin | Counts, history, stock, recent movements |
| `GET, POST /api/users/` | admin | New users are auditor or technician |
| `PATCH /api/users/{id}/` | admin | `role`, `is_active` (non-admin accounts) |
| `POST /api/users/{id}/password/` | admin | Non-admin accounts, or your own |

Status codes: `400` invalid input (`{field: [messages]}`), `401` no valid session, `403` role not
allowed, `409` conflicts with current state (`{code, detail, field?}`), `429` login throttled.

## Layout

```
config/     settings, URLs, health check
accounts/   user and session-token models, authentication, role permissions, user administration
warehouse/  models and constraints, services.py (stock rules), history.py (chart), seed command
```

## Hosted deployment

`build.sh` installs, migrates and seeds; `render.yaml` describes the web service. Step-by-step
instructions are in `DEPLOYMENT.md` in the UI repository.

| | Local | Hosted |
| --- | --- | --- |
| Database | SQLite, `IMMEDIATE` transactions serialise writes | PostgreSQL; a row lock on the shuttle serialises stock operations |
| Server | `runserver` | gunicorn, 1 worker with 4 threads |
| Transport | HTTP | HTTPS redirect and HSTS |
