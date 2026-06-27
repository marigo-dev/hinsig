# Hinsig

Hinsig is an AI-assisted revenue intelligence platform for hotels. It combines
competitor pricing, availability, PMS occupancy and ADR data, market movement,
and hotel-specific targets to produce practical daily pricing recommendations.

The product is designed as a decision-support system: Hinsig AI explains why a
price is recommended, highlights missing or uncertain data, and lets revenue
teams ask follow-up questions without automatically publishing rates.

## Product Highlights

- Competitor price tracking across selectable stay-date ranges
- Correct sold-out detection and nightly market comparisons
- PMS report ingestion for occupancy and ADR data
- Opera Cloud parsing with AI-assisted fallback for other report formats
- Hinsig AI pricing recommendations with confidence, risks, and next actions
- Date-aware conversational analysis with hotel-level verified price facts
- Printable revenue reports with PDF and Excel exports
- English and Turkish interfaces
- Responsive desktop, tablet, and mobile experience
- Multi-tenant SaaS foundations, roles, audit logs, imports, and job tracking

## Architecture

```text
frontend/   Next.js 14 user interface
backend/    FastAPI application and SaaS services
legacy/     Migration notes and compatibility context
*.py        Existing scraper, analytics, pipeline, and recommendation modules
```

The frontend proxies browser requests through `/api`, allowing the application
to run behind a single public origin. The backend uses PostgreSQL for hotel,
price, occupancy, recommendation, import, user, and audit data.

Hinsig AI runs locally through Ollama. The underlying model is intentionally
hidden from the product interface so users interact with one consistent
assistant.

## Local Development

### Prerequisites

- Python 3.11 or newer
- Node.js 20 or newer
- PostgreSQL
- Ollama with the configured local model

Create the PostgreSQL database and update `backend/.env` with the correct
connection values before starting the API. Prepare the default AI model with:

```powershell
ollama pull qwen3:4b
```

### Backend

```powershell
cd backend
py -m venv .venv
.\.venv\Scripts\Activate.ps1
Copy-Item .env.example .env
python -m pip install -r requirements.txt
.\run.bat
```

`run.bat` automatically uses `backend/.venv` when it exists. Otherwise, it
falls back to the system `python` or Windows `py` launcher.

The API and OpenAPI documentation are available at:

```text
http://127.0.0.1:8001
http://127.0.0.1:8001/docs
```

### Frontend

```powershell
cd frontend
Copy-Item .env.example .env.local
npm ci
npm run dev
```

Open the application at:

```text
http://127.0.0.1:3001
```

## AI Recommendation Inputs

Hinsig AI evaluates a structured snapshot containing:

- The hotel's current price
- Competitor prices and availability for the requested stay date
- Market minimum, maximum, and average
- Actual PMS occupancy and ADR when available
- Target occupancy when actual data is missing
- Booking window and day-of-week effects
- Historical market trends and competitor volatility
- Hotel base-price and operational settings

Exact hotel and market prices used in conversational answers are resolved from
verified date-specific data. Conversation history is used only for references
such as "that day" or "that hotel"; it cannot override current market facts.

## Reports

The Reports workspace creates:

- PDF reports optimized for printing
- Excel workbooks with summary, daily performance, and AI insight sheets
- 14, 30, 60, or 90-day reporting windows

PMS report upload remains available from the Dashboard, keeping ingestion and
report generation as separate user workflows.

## Current Scope

Hinsig recommends rates but does not automatically publish them to a channel
manager. Event-based demand forecasting and additional competitor data sources
are planned extensions.
