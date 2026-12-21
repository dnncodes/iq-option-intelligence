# Deployment guide

This project generates signals only. It places no orders and sends nothing to any outward channel.
Deploying it means running a local API, a recorder and an emitter on infrastructure you control.

## 1. What runs where

| Part | Command | When it runs |
|---|---|---|
| API | `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` (from `backend/`) | Always, for the dashboard |
| Recorder | `python -m app.recorder` (from `backend/`) | Only while market data is wanted |
| Emitter | `python -m app.evaluation.emit` (from `backend/`) | On a schedule, for example hourly |
| Frontend | `npm run build` in `frontend/`, then serve `frontend/dist` | Static files |

Bind the API to `127.0.0.1` unless you put a reverse proxy with authentication in front of it.
The API has no login of its own.

## 2. Steps you need to take

1. **Review and merge PR #4**: https://github.com/dnncodes/iq-option-intelligence/pull/4
   The branch `feat/signal-emitter-audit` is mergeable and its checks pass. Merge only after you
   have read the diff.
2. **Confirm CI runs** on the merged branch: GitHub Actions should show the `CI` workflow
   (backend tests and lint, frontend tests, lint and build). A red run must be fixed before deploy.
3. **Choose the host.** Options: a Windows service or scheduled task on this machine, or a small
   Linux VM. Tell me which and I will write the service files.
4. **Create `.env` on the host** from `.env.example`. Fill in the IQ Option values yourself.
   Never paste them into chat, issues or commits. Leave `MARKET_DATA_ENABLED=false` until you
   deliberately want the recorder to connect.
5. **Rotate the IQ Option password** if it has ever been pasted into chat or a file that was
   shared. This has not been confirmed by you yet.
6. **Delete the stray file** `.env.exampl.example` on your machine. It holds no credential values,
   but it is a duplicate of `.env.example` and is not needed.
7. **Decide the recorder schedule.** Forex is closed on weekends, so a recorder running all week
   will log stalls on weekends. Run it during the hours you want data.
8. **Confirm owner decisions** still open in the audit: the strategy 2 averages, the strategy 5
   direction convention, and any ruling on strategy 4's `close[2]` reference.

## 3. Checks before every deploy

```powershell
cd backend
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m pytest -q
cd ..\frontend
npm test
npm run build
```

## 4. Known limits

- The live feed has been checked for two minutes only. The 60-second healthy-session threshold
  is not yet measured over a long run.
- The emitter currently reports no qualifying signal. A stale candle store makes any emitted
  candidate stale; refresh history before reading the emitter output.
- The design artifacts are visual mock-ups with sample data. They are not connected to the API.
