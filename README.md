# Referrix AI

An AI-powered multi-hospital patient referral coordination platform connecting registered hospitals through a centralized network managed by a Super Admin.

> **Current Stage:** Phase 3 — Authentication and Super Admin (Argon2id password hashing, JWT authentication, RBAC & hospital-scoped authorization, Super Admin CLI initialization, login/session management UI, and Super Admin dashboard shell).

---

## Overview

Referrix AI enables:
- **Super Admins** to register and govern hospitals, departments, specialties, liaison accounts, and audit trails across the network.
- **Referring Hospital Liaisons** to conduct natural-language patient referral conversations with an OpenAI-powered assistant that extracts structured clinical referral data, checks completeness, generates referral documents, matches hospitals against verified database resources, and submits referrals.
- **Receiving Hospital Liaisons** to review incoming referral packets, verify live hospital resource availability, accept/reject or request additional information, confirm appointments, and coordinate transfers and handovers.

---

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, React Router, Axios, Lucide React
- **Backend:** Python 3.13, FastAPI, Pydantic, SQLAlchemy 2.x, Alembic, Psycopg 3 (JWT Auth in Phase 3; OpenAI Structured Outputs & Function Calling in Phase 6)
- **Database:** PostgreSQL 16 (Docker Compose)
- **Testing:** Pytest + HTTPX, Vitest + React Testing Library

---

## Project Structure

```text
referrix-ai/
├── .env.example                 # Root reference env vars (Docker Compose + backend + frontend)
├── .gitignore
├── docker-compose.yml           # PostgreSQL 16 service with persistent named volume & healthcheck
├── README.md
├── docs/
│   ├── ARCHITECTURE.md          # Complete system, security, AI, DB & lifecycle design
│   └── DEVELOPMENT_PLAN.md      # 14-phase incremental roadmap and milestones
├── backend/
│   ├── .env.example
│   ├── alembic.ini
│   ├── alembic/
│   │   ├── env.py
│   │   ├── script.py.mako
│   │   └── versions/            # Versioned schema migrations
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── storage/                 # Secure document storage (Phase 8)
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint, lifespan, CORS setup
│   │   ├── core/config.py       # Typed settings via pydantic-settings
│   │   ├── api/v1/
│   │   │   ├── router.py
│   │   │   └── endpoints/health.py
│   │   ├── db/
│   │   │   ├── base.py          # DeclarativeBase, UUID/Timestamp mixins, naming conventions
│   │   │   ├── session.py       # Engine, SessionLocal, get_db, transaction_scope, health probe
│   │   │   └── seed.py          # Idempotent 5-hospital network seed
│   │   ├── models/              # 17 normalized SQLAlchemy 2.x ORM models
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   ├── services/            # Domain & AI services (Phases 3-12)
│   │   └── utils/
│   └── tests/
│       ├── conftest.py          # Isolated PostgreSQL test DB fixtures
│       ├── test_database_and_models.py
│       ├── test_seed.py
│       └── test_health.py
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    ├── vitest.config.ts
    └── src/
        ├── App.tsx
        ├── main.tsx
        ├── index.css
        ├── api/client.ts
        ├── api/health.ts
        ├── components/layout/AppShell.tsx
        ├── pages/SystemStatusPage.tsx
        ├── types/health.ts
        └── test/
```

---

## Prerequisites (Verified Local Versions)

- **Python:** 3.13.x (`python --version`)
- **Node.js:** 24.x (`node --version`)
- **npm:** 11.x (`npm --version`)
- **Git:** 2.x (`git --version`)
- **Docker Desktop:** Required for local PostgreSQL container (`docker info`)

---

## Environment Variables

Copy templates before running services (never commit `.env` files):

- Root `.env` (for Docker Compose — copy from `.env.example`):
  - `POSTGRES_DB`: PostgreSQL database name (e.g., `referrix_ai`)
  - `POSTGRES_USER`: PostgreSQL role username
  - `POSTGRES_PASSWORD`: PostgreSQL password (set locally only)
  - `POSTGRES_PORT`: Host port mapped to container port `5432` (default `5433` to avoid colliding with any local PostgreSQL on `5432`)
- Backend `backend/.env` (copy from `backend/.env.example`):
  - `APP_NAME`, `APP_VERSION`, `APP_ENV`, `API_V1_PREFIX`, `CORS_ORIGINS`
  - `DATABASE_URL`: SQLAlchemy connection URI (e.g., `postgresql+psycopg://<user>:<password>@localhost:5433/referrix_ai`)
  - `TEST_DATABASE_URL`: Isolated test database URI (e.g., `postgresql+psycopg://<user>:<password>@localhost:5433/referrix_ai_test`)
  - `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_ECHO`
  - `JWT_SECRET_KEY`, `JWT_ALGORITHM`, `ACCESS_TOKEN_EXPIRE_MINUTES` (32+ character signing key required in Phase 3+)
- Frontend `frontend/.env` (copy from `frontend/.env.example`):
  - `VITE_API_BASE_URL`, `VITE_APP_NAME`

---

## Database Setup (PostgreSQL via Docker Compose)

From the project root (`C:\Users\SURFACE\.gemini\antigravity\scratch\referrix-ai`):

1. Configure root `.env` from `.env.example`:
   ```powershell
   Copy-Item .env.example .env
   ```
   Edit `.env` to provide a local `POSTGRES_PASSWORD` (and adjust `POSTGRES_PORT` if needed).

2. Start PostgreSQL and wait for its health check:
   ```powershell
   docker compose up -d --wait
   docker compose ps
   ```

3. Stop PostgreSQL (preserving the persistent `referrix_postgres_data` volume):
   ```powershell
   docker compose down
   ```
   *(Do **not** pass `-v` unless you intentionally want to wipe local volume data.)*

---

## Backend Setup, Migrations & Seeding

```powershell
cd backend
Copy-Item .env.example .env
# Update DATABASE_URL and TEST_DATABASE_URL in backend/.env to match your root .env credentials

python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### Run Alembic Migrations

```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

Check current migration status:
```powershell
.\.venv\Scripts\alembic.exe current
```

### Run Idempotent Hospital Seed

Registers the 5 initial network hospitals (University of Gondar, Felege Hiwot, Tikur Anbessa, Debre Markos, Debre Berhan) as `DEMO_SEED` records without fabricating departments, capacities, or resource availability:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.db.seed
```

### Initialize First Super Admin (Phase 3+)

Create the initial `SUPER_ADMIN` account securely via interactive prompt (or `SUPER_ADMIN_EMAIL`, `SUPER_ADMIN_FULL_NAME`, `SUPER_ADMIN_PASSWORD` environment variables). Duplicate initialization is prevented and passwords are never echoed or printed:

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.core.init_super_admin
```

### Start Backend API Server

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify health endpoint:
- API Health: `http://127.0.0.1:8000/api/v1/health` (reports `connected`, `unavailable`, or `not_configured`)
- OpenAPI Docs: `http://127.0.0.1:8000/docs`

---

## Frontend Setup & Run

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173` in your browser to view the Referrix AI shell and live backend + database health status.

---

## Running Tests

Backend (runs against isolated `TEST_DATABASE_URL`, never modifying development data in `DATABASE_URL`):
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

Frontend:
```powershell
cd frontend
npm test
npm run build
```

---

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [14-Phase Development Plan](docs/DEVELOPMENT_PLAN.md)
