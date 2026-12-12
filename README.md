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
- English interface
- Responsive desktop, tablet, and mobile experience
- Multi-tenant SaaS foundations, roles, audit logs, imports, and job tracking

## Screenshots

These screenshots show the English interface with sample hotel data.

### Dashboard

![Dashboard showing daily rates, occupancy, ADR, and competitor prices](docs/screenshots/dashboard.jpg)

### Prices

![Nightly competitor price matrix with a sold-out hotel](docs/screenshots/prices.jpg)

### AI Insights

![AI pricing recommendation with confidence and supporting market signals](docs/screenshots/ai-insights.jpg)

## Architecture

```text
frontend/   Next.js 14 user interface
backend/    FastAPI application and SaaS services
legacy/     Migration notes and compatibility context
*.py        Existing scraper, analytics, pipeline, and recommendation modules
```

### Windows Launchers

| File | Purpose |
| --- | --- |
| `backend/run.bat` | Starts the web API on port 8001. |
| `run.bat` | Opens the legacy Tkinter desktop application. |
| `build.bat` | Packages the legacy desktop application with PyInstaller. |

Start the web frontend with `npm run dev` from `frontend/`. See the
[legacy desktop guide](legacy/README.md) for the desktop version.

The frontend proxies browser requests through `/api`, allowing the application
to run behind a single public origin. The backend uses PostgreSQL for hotel,
price, occupancy, recommendation, import, user, and audit data.

Hinsig AI runs locally through Ollama. The underlying model is intentionally
hidden from the product interface so users interact with one consistent
assistant.

## Clean Setup on Windows

### Prerequisites

- Git and PowerShell
- Python 3.11 or newer with the Windows Python launcher and Tcl/Tk support
- Node.js 20 or newer with npm
- PostgreSQL running locally, with `createdb` and `psql` available in PowerShell
- Google Chrome and internet access for competitor scans and the initial ChromeDriver download
- Ollama for model-generated recommendations and explanations

### 1. Clone the repository and initialize PostgreSQL

```powershell
git clone https://github.com/marigo-dev/hinsig.git
Set-Location hinsig
createdb -h localhost -p 5432 -U postgres trivago_bot
psql -h localhost -p 5432 -U postgres -d trivago_bot -v ON_ERROR_STOP=1 -f schema.sql
```

If PowerShell cannot find the PostgreSQL tools, add the PostgreSQL installation's
`bin` directory to your PATH or run the tools by their full paths. Use the
password you set for the PostgreSQL user during installation. The schema creates
the base tables and the default hotel workspace. The API creates the additional
SaaS tables on startup.

### 2. Configure and start the backend

From the repository root, open the first PowerShell window:

```powershell
Set-Location backend
py -m venv .venv
Copy-Item .env.example .env
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Set `DB_PASSWORD` in `backend/.env` to your PostgreSQL password. If you used
different connection settings, update `DB_HOST`, `DB_PORT`, `DB_NAME`, and
`DB_USER` to match. Keep `ALLOW_DEMO_AUTH_BYPASS=false` for sign-in.

Start Ollama and run `ollama pull qwen3:4b` to download the default model.
The API can run without Ollama. Pricing uses its fallback path when the model
is unavailable and enough pricing data exists.

Start the backend from the `backend` directory and leave it running:

```powershell
.\run.bat
```

Check [API health](http://127.0.0.1:8001/health) for a healthy database connection.
The [API documentation](http://127.0.0.1:8001/docs) is also available locally.

### 3. Start the frontend and sign in

Open a second PowerShell window at the repository root:

```powershell
Set-Location frontend
Copy-Item .env.example .env.local
npm ci
npm run dev
```

Open the [sign-in page](http://127.0.0.1:3001/login) and use the prefilled local
development account. Continue using `127.0.0.1` for the frontend so the browser
uses the same session cookie. Keep this setup local because the development
account uses a built-in password.

### 4. Set up your hotel and verify the workflow

1. In **Settings**, review the hotel, capacity, currency, base rate, and occupancy target.
2. In **Hotels**, select the competitors to track and save the selection. Use **Admin > Hotel Mappings** to complete any missing Trivago mappings.
3. In **Prices**, run a scan for a short date range. Upload a PMS report from the **Dashboard** to populate occupancy and ADR.
4. In **Reports**, select a report type and download both a PDF and an Excel file while signed in.

A clean installation starts without historical prices, PMS records, or custom
hotel mappings. To move an existing installation, restore an authorized
PostgreSQL backup into the target database in place of initializing an empty one.

## AI Recommendation Inputs

Hinsig AI evaluates a structured snapshot containing:

- The hotel's current price
- Competitor prices and availability for the requested stay date
- Market minimum, maximum, and average
- Actual PMS occupancy and ADR when available
- The configured occupancy target and a 50% pricing assumption when actual occupancy is unavailable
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
