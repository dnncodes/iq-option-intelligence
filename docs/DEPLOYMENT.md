# Deployment guide

This project generates signals only. It places no orders. The one outward channel is the optional
Telegram notifier (section 5), which posts validated signals and their results to a chat you
configure, and only when `TELEGRAM_ENABLED=true`.

Deploying it means running an API, optionally a recorder, an emitter and a notifier, on a
machine you control.

## 1. What runs

| Part | Command (from `backend/`) | When it runs |
|---|---|---|
| API and dashboard | `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000` | Always |
| Recorder | `python -m app.recorder` | Only while live one-second bars are wanted |
| Emitter | `python -m app.evaluation.emit` | On a schedule, for example every 6 hours (about 11 minutes a run, about 1 GB of memory) |
| Notifier | `python -m app.notify` | Only if Telegram delivery is wanted |

After `npm run build` in `frontend/`, the API serves `frontend/dist` itself. One process then
serves the dashboard at `/` and the JSON at `/api`, on one origin, so no CORS or proxy setup is
needed. Without a build the API still runs, and `npm run dev` serves the dashboard on port 5173.

## 2. Security model

- **The API has no login.** Bind it to `127.0.0.1`. To expose it, put a reverse proxy with
  authentication and TLS in front of it. Do not bind it to `0.0.0.0` on its own.
- Every endpoint is read-only (`GET`). The API never writes the database or calls the provider.
- Every response carries `X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, a
  `Content-Security-Policy` (own origin only; the `/docs` page is the one exception) and
  `Cross-Origin-Opener-Policy`.
- Secrets (`IQ_SSID`, `IQ_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `APP_SECRET_KEY`) are read from `.env`,
  registered with the log filter so they are redacted, and never returned by an endpoint.
  `/api/config/status` reports only whether each is set.
- `.env`, `backend/data/` and `logs/` are git-ignored. Never commit real values.
- `.env.example` is tracked and must stay blank. A test fails if it holds a credential, a bot token
  or a chat id, or if it switches market data or Telegram on. If that test fails, run
  `git restore .env.example`. The file has twice been overwritten with the contents of `.env` by
  something outside the repository (an editor or sync tool is the likely cause); no commit has
  ever contained those values.

## 3. Before every deploy

```powershell
.\scripts\deploy-check.ps1
```

It runs the backend lint and tests, the frontend type check, lint and tests, the audit of runtime
dependencies, and the production build. It stops at the first failure. CI runs the same checks
plus `pip-audit` on every pull request.

## 4. Setting up a host

1. Install Python 3.12 and Node 22. Create the environment and install:
   `py -3.12 -m venv backend\.venv`, then `backend\.venv\Scripts\python.exe -m pip install -e "backend[dev]"`,
   then `npm ci` in `frontend/`.
2. Copy `.env.example` to `.env` and fill it in on the host. Leave `MARKET_DATA_ENABLED=false`
   until you deliberately want the recorder or a backfill to connect.
3. Run `.\scripts\deploy-check.ps1`, then start the app with `.\scripts\dev.ps1 -Production`
   (add `-Record` to record live bars). It runs one hidden API process that serves the built
   dashboard at http://127.0.0.1:8000, and `.\scripts\dev.ps1 -Stop` stops it. Logs are in `.run\logs`.
   If the launcher refuses to start:
   - `Already running` means a process recorded in `.run\pids.json` is still alive. Run `-Stop` first.
     If every recorded process has exited, the file is stale and the next start removes it.
   - `Port 8000 is already in use by PID n` means another process holds the port. `-Stop` does not
     stop it, because the launcher did not start it. Check what it is, then stop it yourself with
     `taskkill /PID n /T /F`.
   - `-Stop` only stops a recorded PID that is still a process from this project folder. A PID that
     Windows has reused for another program is left alone.
4. Fetch history (section 6), then run the emitter once so the dashboard has a current candidate.
5. Run the API as a service (Windows service or scheduled task, or `systemd` on Linux) so it
   restarts after a reboot. Keep `LOG_LEVEL=INFO`.
6. **Keep the host clock synchronised** (NTP; on Windows run `w32tm /resync` from an elevated
   prompt). Candle age, feed age and signal expiry are computed from the host clock. The
   dashboard shows a warning when the newest bar is ahead of the host clock; the machine this was
   developed on was found about 4 minutes slow.
7. Rotate the IQ Option password and session id if either was ever pasted into chat or a shared
   file.

## 5. Telegram notifier

`python -m app.notify --check` confirms the bot token and posts nothing. It does not test the chat id.
With `TELEGRAM_ENABLED=false` the notifier is a dry run. Set it to `true` only when the chat id is
correct, because a posted message cannot be recalled. The History page lists what the notifier
has posted and how each signal resolved, so it stays empty until the first post.

`TELEGRAM_MODE` chooses what is posted:

- `off`: nothing is posted.
- `validated_only`: only the Tier 1 signal, when every gate passes on a live feed. Tagged `[VALIDATED]`.
- `guaranteed_15m`: Tier 1 as above, plus a Tier 2 advisory when 14 minutes pass on a live feed with
  no Tier 1 signal. Tagged `[ADVISORY — Best Available | Unvalidated]`, with its missing gates and
  `win rate: not validated`. An advisory is posted only when a strategy gives a direction. Otherwise
  the log says "no directional evidence" and the timer keeps running.

If the notifier log shows `chat not found`, the chat id is wrong or the bot is not a member of that
chat. The token is fine. Add the bot to the chat, send it a message there, and correct
`TELEGRAM_CHAT_ID`. Each advisory window makes three attempts, then records FAILED and waits for the
next window. A missed window is not retried.

## 6. Data and refreshing it

History is stored in `backend/data/iq_intelligence.db`. To refresh seven days of one-minute
candles for every scanned symbol (needs `IQ_SSID` and `MARKET_DATA_ENABLED=true`):

```powershell
cd backend
.\.venv\Scripts\python.exe -m app.market.backfill_all --days 7 --size 60 --report ..\docs\audit\backfill.json
.\.venv\Scripts\python.exe -m app.evaluation.emit
```

Check what was stored. This is read-only and exits non-zero if any candle is malformed:

```powershell
.\.venv\Scripts\python.exe -m app.market.integrity --days 7 --report ..\docs\audit\integrity.json
```

It reports, per symbol, the rows, the span, coverage against one candle per minute, timestamps
off the minute, candles whose high and low do not bracket open and close, non-positive prices and
gaps. Gaps are reported and never filled.

The backfill is idempotent and can be repeated. A candidate older than 15 minutes is shown as
stale, so run the emitter after every backfill. Forex and stock symbols are closed at weekends and
on holidays, so their history has gaps there; the OTC symbols trade continuously.

## 7. Known limits

- **Memory.** An emitter run holds all 286 symbols' history and needs about 1 GB free. On a 4 GB
  machine running other applications it ran out of memory (`MemoryError`), and the squeeze also
  made the recorder reconnect, which resets Strategy 1's run of contiguous candles. Run the
  emitter on a host with at least 2 GB free, or run it when the recorder is not needed.
- Payouts are not available from the provider access in use, so no expected value is computed and
  no payout figure is shown. Every payout cell reads "unavailable".
- No strategy family passes the admission test at present, so the emitter reports no actionable
  signal. This is a finding about the strategies, not a fault.
- A win rate is shown only from 200 decided trades. The signal log has no decided trades until the
  notifier has posted signals and their results.
- Strategies 2 to 7 are evaluated by the emitter but not run live. Only strategy 1 runs on the
  live feed, and it needs 39 contiguous one-minute candles from the recorder.
- There is no paper-trading account, automation or order placement. The history page shows these
  as not built.
- The recorder's healthy-session threshold of 60 seconds has been checked over short runs only.
  Run it for a full session and watch the log before relying on it.
- Owner decisions still open in `docs/audit`: the strategy 2 averages, the strategy 5 direction
  convention, and any ruling on strategy 4's `close[2]` reference.
