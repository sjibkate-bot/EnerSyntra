# EnerSynvra

**The Intelligent Operating System for Renewable Energy**
ERP · EPC · AI · IoT · Predictive Maintenance
*An Iniksa Technologies Product*

One platform, from lead generation to lifetime energy asset management.

## What is in this branch

| Part | Where | Status |
| --- | --- | --- |
| Posting engine (versioned rules, maker-checker, idempotency, reversals, simulator) | `src/enersyntra/posting/` | Built, 39 tests |
| PostgreSQL ledger: journals, lines and event markers in one transaction; posted rows immutable | `src/enersyntra/posting/pg_ledger.py`, `migrations/` | Built |
| Tenant isolation with PostgreSQL row-level security; app connects as a non-owner role | `migrations/001_init.sql`, `src/enersyntra/platform/db.py` | Built, tested |
| Login: argon2 password hashes, signed access tokens (JWT); role checks | `src/enersyntra/platform/auth.py`, `src/enersyntra/api/deps.py` | Built (OIDC/Keycloak in Phase 1) |
| API: dashboard, CRM, projects, finance (journals, trial balance, simulate, post), energy alerts | `src/enersyntra/api/` | Built, 13 API tests |
| Web app: landing page, login, dashboard, CRM, projects, ledger, energy preview | `apps/web/` | Built |
| Survey & engineering, commercial, procurement, asset lifecycle screens | `apps/web` placeholders | Planned (see build plan) |

## Run everything in Docker

```bash
docker compose up --build -d      # db, one-off setup (migrate + demo data), api, web
```

Open http://localhost:8080. The API is also on http://localhost:8000 (docs at `/docs`).
Change ports with `WEB_PORT`, `API_PORT` or `DB_PORT`; set `ENERSYNTRA_JWT_SECRET` before any shared use.
`docker compose down` stops it; `docker compose down -v` also deletes the database.

## Run it locally from source

Requirements: Python 3.12+, Node 20+, and PostgreSQL 16 (or Docker).

```bash
# 1. Database
docker compose up -d db                 # or use your own PostgreSQL 16 (user postgres / postgres)

# 2. Backend
pip install -e ".[dev]"
python scripts/db.py reset              # create database, apply migrations, load the demo company
uvicorn enersyntra.api.app:app --reload --port 8000

# 3. Web app (in another terminal)
cd apps/web
npm install
npm run dev                             # http://localhost:5173  (proxies /api to port 8000)
```

Sign in with **demo@iniksa.com** / **EnerSynvra@2026** (admin). Other demo users: `finance@iniksa.com`
(finance) and `sales@iniksa.com` (sales, cannot post journals); same password.

The demo company, its customers, projects and alerts are fictional sample data.

### Configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENERSYNTRA_DATABASE_URL` | `postgresql+psycopg://enersyntra_app:enersyntra_app@localhost:5432/enersyntra` | App connection (non-owner role, RLS applies) |
| `ENERSYNTRA_ADMIN_DATABASE_URL` | `postgresql+psycopg://postgres:postgres@localhost:5432/enersyntra` | Migrations and seeding only |
| `ENERSYNTRA_JWT_SECRET` | development value | **Set a long random secret in every real environment** |
| `ENERSYNTRA_JWT_TTL_MINUTES` | `480` | Access-token lifetime |
| `ENERSYNTRA_CORS_ORIGINS` | `http://localhost:5173` | Allowed browser origins |

Change the `enersyntra_app` role password in `migrations/001_init.sql` (or with `ALTER ROLE`) outside local development.

## Tests and checks

```bash
pytest                      # 52 tests: engine, golden ledger, property tests, API + tenant isolation
mypy src                    # strict type check
cd apps/web && npm run build   # TypeScript check + production build
```

API tests need a reachable PostgreSQL and use a separate `enersyntra_test` database; they are skipped otherwise.

## Layout

```
src/enersyntra/
  platform/     config, database sessions with tenant scoping, authentication
  posting/      posting engine, rules, in-memory and PostgreSQL ledgers, simulator, India EPC template
  api/          FastAPI app: auth, dashboard, CRM, projects, finance, energy
migrations/     SQL migrations (schema, row-level security, immutability triggers, app role)
scripts/db.py   migrate / seed / reset
apps/web/       React + TypeScript web app (Vite)
tests/          engine, golden ledger, property tests, API tests
docs/adr/       architecture decision records
```

## Known limits of this version

- Posting rules come from the illustrative India EPC template in code; rule storage and the rule editor come in Phase 1.
- The exception queue for refused postings is returned in the API response, not yet stored.
- Energy alerts are sample data; live inverter connections arrive in release 2.
- Account codes and tax treatment are illustrative and must be confirmed by a CA before customer use.
