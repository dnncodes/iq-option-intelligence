# IQ Option AI Trading Intelligence

Signal generation only. This platform does not place orders, does not manage accounts and does not
guarantee any win rate. It is a recommendation tool, not financial advice.

## Status

The backend includes the market-data adapter, a recorder, a history backfill, strategies 1 and 3–7,
and a signal emitter that writes `docs/signals/latest-signal.json`, and an optional Telegram notifier
(off unless `TELEGRAM_ENABLED=true`). No orders are placed. See `docs/DEPLOYMENT.md` to run it.

The live feed is off by default (`MARKET_DATA_ENABLED=false`) and must be enabled explicitly. The
emitter currently reports **no qualifying signal**: no strategy family passes the admission test.
See `docs/provider-verification.md` for what the provider access covers.

## Layout

```
backend/    Python 3.11+ FastAPI service (settings, redacted logging, API)
frontend/   React + TypeScript + Vite dashboard
docs/       Provider verification and design notes
```

## Setup

Backend (PowerShell):

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Frontend (PowerShell, in a second terminal):

```powershell
cd frontend
npm install
npm test
npm run build
npm run dev
```

Open http://localhost:5173. The dev server proxies `/api` to the backend on 127.0.0.1:8000.

## Pages

The frontend has two pages, switched by the URL hash:

- **Dashboard** (`#/`): the most active assets of the last scan (not a payout ranking), live strategy
  results for the selected asset, the emitter's slot status and
  last candidate with its training and held-out evidence, the agreement gauge, and the reasons a
  candidate is not a signal to act on.
- **History** (`#/history`): signals that were emitted and how they resolved, summary figures, and a
  martingale ladder planner. Live trading is locked and automation is off.

Neither page invents a value. A figure the backend cannot supply (payouts, paper balance, P&L,
profit factor, drawdown, a win rate below 200 decided trades) shows "—" with the reason. The pages
read `GET /api/dashboard`, `/api/performance`, `/api/emitted` and `/api/history`, all read-only.

## Configuration

Copy `.env.example` to `.env` and fill it in locally. `.env` is git-ignored. Secrets are never
returned by the API and are redacted in logs.

## Security

- Credentials stay on the backend. The browser never receives session values.
- `/api/config/status` reports whether a credential is set, never its value.
- Do not commit `.env` or paste session tokens into chat or issues.
