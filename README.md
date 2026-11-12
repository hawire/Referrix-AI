# Referrix AI

An AI-powered multi-hospital patient referral coordination platform connecting registered hospitals through a centralized network managed by a Super Admin.

> **Current Stage:** Phase 1 — Project Architecture and Initialization (Initial frontend shell, backend health-check endpoint, environment templates, architecture docs, and 14-phase roadmap).

---

## Overview

Referrix AI enables:
- **Super Admins** to register and govern hospitals, departments, specialties, liaison accounts, and audit trails across the network.
- **Referring Hospital Liaisons** to conduct natural-language patient referral conversations with an OpenAI-powered assistant that extracts structured clinical referral data, checks completeness, generates referral documents, matches hospitals against verified database resources, and submits referrals.
- **Receiving Hospital Liaisons** to review incoming referral packets, verify live hospital resource availability, accept/reject or request additional information, confirm appointments, and coordinate transfers and handovers.

---

## Tech Stack

- **Frontend:** React, TypeScript, Vite, Tailwind CSS, React Router, Axios, Lucide React
- **Backend:** Python 3.13, FastAPI, Pydantic (SQLAlchemy & Alembic in Phase 2; JWT Auth in Phase 3; OpenAI Structured Outputs & Function Calling in Phase 6)
- **Database:** PostgreSQL (Phase 2+)
- **Testing:** Pytest + HTTPX, Vitest + React Testing Library

---

## Project Structure

```text
referrix-ai/
├── .env.example                 # Reference environment variables
├── .gitignore
├── README.md
├── docs/
│   ├── ARCHITECTURE.md          # Complete system, security, AI, DB & lifecycle design
│   └── DEVELOPMENT_PLAN.md      # 14-phase incremental roadmap and milestones
├── backend/
│   ├── .env.example
│   ├── pyproject.toml
│   ├── requirements.txt
│   ├── alembic/                 # Database migrations (Phase 2)
│   ├── storage/                 # Secure document storage (Phase 8)
│   ├── app/
│   │   ├── main.py              # FastAPI entrypoint & CORS setup
│   │   ├── core/config.py       # Typed settings via pydantic-settings
│   │   ├── api/v1/
│   │   │   ├── router.py
│   │   │   └── endpoints/health.py
│   │   ├── db/                  # Database session & base (Phase 2)
│   │   ├── models/              # Normalized SQLAlchemy models (Phase 2)
│   │   ├── schemas/             # Pydantic request/response schemas
│   │   ├── services/            # Domain & AI services (Phases 3-12)
│   │   └── utils/
│   └── tests/
│       └── test_health.py
└── frontend/
    ├── .env.example
    ├── index.html
    ├── package.json
    ├── tsconfig.json
    ├── vite.config.ts
    └── src/
        ├── App.tsx
        ├── main.tsx
        ├── index.css
        ├── api/client.ts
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
- **PostgreSQL:** Required starting in **Phase 2** (local native PostgreSQL 16+ or PostgreSQL via Docker).

---

## Quick Start (Phase 1)

### 1. Backend Setup & Run

```powershell
cd backend
Copy-Item .env.example .env
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 127.0.0.1 --port 8000
```

Verify health endpoint:
- API Health: `http://127.0.0.1:8000/api/v1/health`
- OpenAPI Docs: `http://127.0.0.1:8000/docs`

### 2. Frontend Setup & Run

```powershell
cd frontend
Copy-Item .env.example .env
npm install
npm run dev
```

Open `http://localhost:5173` in your browser to view the Referrix AI shell and live backend health status.

### 3. Run Phase 1 Tests

Backend:
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v
```

Frontend:
```powershell
cd frontend
npm test
```

---

## Documentation

- [System Architecture](docs/ARCHITECTURE.md)
- [14-Phase Development Plan](docs/DEVELOPMENT_PLAN.md)
