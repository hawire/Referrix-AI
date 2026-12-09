# Referrix AI — Production Deployment Guide (Phase 14)

This guide covers deploying the completed Referrix AI platform (Phases 1–14) safely without exposing credentials, PHI, or private PDF storage.

---

## 1. Architecture & Artifacts

- **Database:** PostgreSQL 16 (`referrix_ai`) managed with Alembic migrations (`backend/alembic/versions/`).
- **Backend API:** FastAPI + Uvicorn (`backend/Dockerfile`, non-root `referrix` user, runs `alembic upgrade head` then `uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers`).
- **Private PDF Storage:** Server-side directory controlled by `STORAGE_ROOT` (mounted to persistent volume `/app/storage` in Docker). Never served publicly.
- **Frontend SPA:** Vite + React production bundle (`frontend/Dockerfile`, Nginx serving static assets with SPA `try_files $uri $uri/ /index.html` fallback and `/api/` reverse proxy).
- **Orchestration:** `docker-compose.prod.yml` for VPS/Docker hosts, or independent deployment of `backend/` (Render, Railway, Cloud Run, Fly.io) + `frontend/` (Vercel, Netlify, Cloudflare Pages, Nginx).

---

## 2. Production Environment Variables

### Backend (`backend/.env` or Secret Manager)

| Variable | Required in Prod | Description |
|---|---|---|
| `APP_ENV` | Yes (`production`) | Enables strict JWT strength + HTTPS `CORS_ORIGINS` startup validation. |
| `DATABASE_URL` | Yes | PostgreSQL URI (`postgresql+psycopg://user:pass@host:5432/referrix_ai?sslmode=require` recommended for remote DBs). |
| `JWT_SECRET_KEY` | Yes | Cryptographically random 32+ char secret (no placeholder/dev markers). |
| `JWT_ALGORITHM` | No (`HS256`) | Restricted to `HS256`, `HS384`, `HS512`. |
| `CORS_ORIGINS` | Yes | Comma-separated explicit `https://` origins (wildcards `*` and `localhost` are rejected in `production`). |
| `STORAGE_ROOT` | Yes (`/app/storage`) | Private directory for generated A4 PDF packets. |
| `AI_PROVIDER` | No (`openai`) | Primary AI conversation provider (`openai` or `openai_compatible`). |
| `AI_EXTRACTION_PROVIDER` | No (`openai`) | Structured extraction provider (`openai` or `openai_compatible`). |
| `OPENAI_API_KEY` | Recommended | OpenAI API key shared by chat conversations and structured extraction (strictly server-side). |
| `OPENAI_MODEL` | No (`gpt-4o-mini`) | Active OpenAI chat and extraction model ID. |
| `AI_BASE_URL` | No (`https://api.openai.com/v1`) | OpenAI API base URL. |
| `AUTH_RATE_LIMIT_MAX_ATTEMPTS` | No (`15`) | Brute-force login limit per IP+email per window. |
| `ETHIO_TELECOM_SMS_ENABLED` | No (`false`) | Set `true` only once carrier API URL & key are approved. |
| `ETHIO_TELECOM_SMS_API_URL` | Optional | HTTPS endpoint for Ethio Telecom SMS gateway. |
| `ETHIO_TELECOM_SMS_API_KEY` | Optional | Gateway credential (secret manager only). |
| `EMAIL_NOTIFICATIONS_ENABLED` | No (`false`) | Set `true` when SMTP host/credentials are configured. |

### Frontend (`frontend/.env`)

- `VITE_API_BASE_URL`: Full `https://api.example.org` URL when hosted separately, or leave empty (`""`) when Nginx/reverse proxy serves `/api/` on the same origin.
- `VITE_APP_NAME`: `Referrix AI`.

---

## 3. Database Migrations, Seeding & Super Admin

Run against the production PostgreSQL instance before opening traffic:

```bash
cd backend
alembic upgrade head
python -m app.db.seed            # Idempotently ensures DB-CSH, DM-CSH, FH-CSH, TASH, UOG-CSH exist
python -m app.core.init_super_admin
```

Verify Alembic head matches `7c2d9a4e1b10`:

```bash
alembic current
```

---

## 4. Production Startup Commands

### Option A: Docker Compose Production Stack

```bash
docker compose -f docker-compose.prod.yml --env-file .env.prod up -d --build
```

### Option B: Direct Host / PaaS Commands

Backend:
```bash
cd backend
alembic upgrade head
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 2 --proxy-headers
```

Frontend:
```bash
cd frontend
npm ci
npm run build
# Serve frontend/dist via Nginx (see frontend/nginx.conf) or CDN with /index.html SPA fallback
```

---

## 5. Health Check & Monitoring

Probe backend + PostgreSQL connectivity:

```bash
curl -fsS https://your-domain.example/api/v1/health
```

Expected healthy payload includes `"status": "ok"` and `"database": "connected"`. Never log clinical patient fields or bearer tokens in reverse-proxy access logs or application telemetry.

---

## 6. Backup & Disaster Recovery

1. **Automated PostgreSQL Backups:**
   ```bash
   pg_dump "$DATABASE_URL" --format=custom --no-owner --no-acl -f "referrix_backup_$(date +%F).dump"
   ```
   Encrypt dumps at rest and store off-host alongside the `STORAGE_ROOT` PDF directory snapshot.
2. **Restore Procedure:**
   ```bash
   pg_restore --clean --if-exists --no-owner --no-acl -d "$DATABASE_URL" referrix_backup_YYYY-MM-DD.dump
   alembic upgrade head
   ```

---

## 7. Troubleshooting

- **Startup fails with `JWT_SECRET_KEY` or `CORS_ORIGINS` error in production:** Verify `JWT_SECRET_KEY` has >= 32 chars with high entropy and `CORS_ORIGINS` uses `https://` without `localhost` or `*`.
- **`503 Service Unavailable` during AI chat or extraction:** `OPENAI_API_KEY` is unset or contains a placeholder marker in `backend/.env`. Run `python -m app.services.ai.diagnostics` from `backend/` to verify key loading and authentication.
- **`502 Bad Gateway` / `HTTP 401 invalid_api_key`:** The configured `OPENAI_API_KEY` was rejected by OpenAI (e.g., revoked, copied partially, or missing leading `sk-` prefix). Run `python -m app.services.ai.diagnostics` for a secret-safe diagnosis.
- **`GET /api/v1/health` reports `degraded`:** Check `DATABASE_URL` reachability, SSL mode, firewall rules, and PostgreSQL health.
- **SPA route refresh returns 404:** Ensure web server/CDN falls back unknown non-`/api/` routes to `/index.html` (configured in `frontend/nginx.conf`).
