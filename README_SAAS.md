# Hinsig SaaS Migration

This repo now has a first SaaS scaffold next to the working desktop app.

## Structure

```text
backend/   FastAPI API that reuses the existing scraper, DB, analytics, alerts
frontend/  Next.js dashboard shell
legacy/    Notes for the current desktop app migration path
```

## Backend

```bat
cd backend
copy .env.example .env
pip install -r requirements.txt
run.bat
```

API docs:

```text
http://127.0.0.1:8001/docs
```

Useful first calls:

```text
GET  /health
POST /setup/database
POST /setup/seed
GET  /dashboard
POST /dashboard/scrape
```

`POST /dashboard/scrape?wait=true` runs the current Selenium scraper in the API
request. Without `wait=true`, it queues a FastAPI background task.

## Frontend

```bat
cd frontend
copy .env.example .env.local
npm install
run.bat
```

Then open:

```text
http://127.0.0.1:3001
```

## Migration Order

1. Keep the desktop app stable.
2. Use the FastAPI adapter endpoints to expose current DB analytics.
3. Move scraper execution from direct Selenium calls into a queue worker.
4. Add real auth, tenants, hotel CRUD, notification settings, and billing.
5. Replace legacy imports one module at a time with backend-native services.
