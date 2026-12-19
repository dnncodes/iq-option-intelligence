# Provider verification

Status: **not verified**. Live market data is disabled (`MARKET_DATA_ENABLED=false`).

## Candidate endpoint

`wss://iqoption.com/echo/websocket`

Community libraries (for example iqoptionapi and the npm `iqoption` package) use this endpoint.
IQ Option does not publish it as a documented, supported public API. Its message protocol is undocumented.

## What was checked (2026-12-18)

| Check | Result |
|---|---|
| Official public API documentation | Not found in web search. |
| Automated-access clause in terms | Not verified. The terms page is script-rendered and could not be read. |
| Broker guidance on bots | IQ Option's own blog publishes a trading-bot guide, which is not the same as permission. |

## Observed traffic (probe, 2026-12-18)

Probed with the owner's session value from `.env`. Only frame shapes were recorded.

| Step | Observed |
|---|---|
| Connect | Opens in about 2.4 s. |
| Passive (no auth) | Server sends `timeSync` (int payload) about once per second and closes cleanly (code 1000) after about 11 s. |
| Send `{"name":"ssid","msg":<value>}` | Replies `profile` (with `request_id`) and `front` (with `session_id`), then `timeSync`. |
| Control: invalid session value | Replies `profile` without `request_id`, then closes (code 1000). No `front` message. |

Interpretation: the real session produces a distinct reply. The control shows the difference is
not caused by the connection itself. This is an observation, not a documented contract. The
message names and the shape of the auth frame come from community libraries and were confirmed
only by this probe.

Not yet observed: instrument list, candles, tick subscription, heartbeat format, and whether the
server requires a reply to `timeSync`. Those need further probes before the adapter can be built.

### Instrument-list probes (failed so far)

- Community library source (`iqoptionapi/iqoptionapi`, `ws/chanels/instruments.py`) uses
  `{"name":"sendMessage","request_id":...,"msg":{"name":"get-instruments","version":"4.0","body":{"type":...}}}`,
  with types `forex`, `crypto`, `cfd`, `digital-option`, `turbo-option`, `binary-option`.
- Sent with the owner's session after `ssid`: no reply. Only `profile`, `front` and `timeSync` came back.
- The earlier guess (version 1.0, no `body`) also got no reply.
- Possible causes: the library is out of date for the current server; a handshake step is missing;
  or the reply uses a name we did not capture. These are not yet distinguished.

### Candle stream (verified, 2026-12-18)

- Sent: `{"name":"subscribeMessage","msg":{"name":"candle-generated","params":{"routingFilters":{"active_id":1,"size":1}}}}`
- Received: 56 `candle-generated` frames in 15 s. Step between frames is 0 s or 1 s. `size` 1 means 1-second candles.
- Fields seen: `active_id, ask, at, bid, close, from, id, max, min, open, phase, size, to, volume`.
- Prices for `active_id` 1 were around 1.068, consistent with EUR/USD. The instrument name for `active_id` 1 is still not verified. It must come from the instrument list, which we have not yet retrieved.

### Instrument list (verified, 2026-12-18)

- `api_option_init_all` (`msg` empty) replies `api_option_init_all_result`. Result sections: `binary` (272 actives), `turbo` (256), `currency`, `groups`, `is_buyback`.
- `sendMessage` with `get-initialization-data` v3.0 replies `initialization-data`. Sections: `binary` (272), `turbo` (256), `blitz` (264).
- Each active is keyed by its string id under `actives`, with fields such as `id`, `description`, `exchange`, `enabled`, `is_suspended`, `group_id`, `minimal_bet`, `maximal_bet`, `deadtime`.
- **Active id 1 is not present in any section of either reply.** So `active_id` 1 cannot be confirmed as EUR/USD from this data. The candle stream for id 1 still carries valid prices, but its instrument name is unknown.
- The `get-instruments` request from the library (types `forex`, `crypto`, `cfd`) still gets no reply. Forex and crypto lists may come from another request.
- The `get-instruments` version 1.0 frame with `body.type` `forex`, pasted by the owner, also got no reply. Neither did its `active-commission-changed` follow-up subscription.
- Versions 1.0, 2.0, 3.0 and 4.0 of `get-instruments` (type `forex`) all got no reply.
- The pasted `instruments` frame claiming active_id 1 is EUR/USD was **not** received from the server.
- The pasted `session` frame (`ddaba37e-768e-...`) is the SSID with dashes added. The server's `front` message is not that value.
- Adding browser-style `Origin` and `User-Agent` headers did not change the reply to `get-instruments`.
- Pasted frames are text summaries, not raw captures. Only frames copied from DevTools' WS Messages tab are reliable evidence.

### EUR/USD mapping (verified 2026-12-18)

- The instrument catalogue is inside `initialization-data` (request `get-initialization-data`, version 3.0), under `actives`, keyed by numeric ID. Each entry has `id`, `name` and `enabled` / `is_suspended`.
- EUR/USD entries: **1861** = `front.EURUSD-op` (enabled, not suspended); **76** = `front.EURUSD-OTC` (enabled, suspended).
- Active ID 1 does not exist in the catalogue. The earlier claim that it is EUR/USD was wrong.
- The `candle-generated` stream for ID 1861 returns 1-second candles at about 1.0674, matching the EUR/USD chart in the owner's screenshot.
- Caveat: `EURUSD-op` is inferred from the catalogue name and the price match. The catalogue does not state the instrument type, so confirm before relying on it.

### Authentication (verified from DevTools screenshots, then tested, 2026-12-18)

- The browser logs in with `{"name":"authenticate","request_id":...,"local_time":...,"msg":{"ssid":...,"protocol":3,...}}`. The `protocol` value is read from the screenshot and the rest of the message is cut off, so other fields are unknown.
- The server replies `{"name":"authenticated","msg":true,"client_session_id":...}`.
- Our earlier `ssid` frame never produced `authenticated`, so earlier probes ran unauthenticated.
- The `front` message carries a host name (for example `ws06...`), not the session ID.
- With the `authenticate` frame, `initialization-data` and `resources.get-resources` reply. `get-instruments` still gets no reply, for versions 1.0, 2.0, 4.0 and with the browser's envelope (`local_time` included).
- Candle subscription still works. It did not require authentication.

### Live adapter check (2026-12-18)

- Adapter `backend/app/market/iq_adapter.py`, built only on the verified formats above.
- Catalogue fetch: 286 entries. Active 1861 (`front.EURUSD-op`) present.
- Live run of 20 seconds on active 1861: state LIVE, 77 bars, 0 rejected, 0 dropped, 0 reconnects. Clean stop.
- Heartbeat is not replied to, because its format is unverified. Stalls are detected by silence (15 s by default).

### Mismatches with the pasted capture

- The pasted note said the session `id` equals the SSID. The live `front` message is a 36-character string that does **not** equal the SSID.
- The pasted candle frame omits `ask`, `bid`, `id` and `phase`. The live frame has them.
- The pasted `profile` was abbreviated, and it included an account identifier. Neither is recorded here.

### Browser network notes (pasted by owner)

The notes describe analytics endpoints (`event.iqoption.com`, telemetry, version check) and say
trading data is on a WebSocket, without showing any frames. They cannot supply the request format.

### Historical candles (verified 2026-12-18, owner-approved read-only probe)

- Request: `{"name":"sendMessage","request_id":...,"local_time":...,"msg":{"name":"get-candles","version":"2.0","body":{"active_id":1861,"size":60,"to":<epoch>,"count":500}}}`
- Reply: `{"name":"candles","request_id":...,"msg":{"candles":[...]}}`, candle keys `at, close, from, id, max, min, open, to, volume`.
- Version 2.0 answers. Versions 1.0 and the name `candles-history` got no candle reply.
- Limits observed: 500 candles per request; history reached at least 7 days back.
- Backfill (`python -m app.market.backfill --active 1861 --size 60 --days 7`): 7,500 candles, 15 pages, 0 rejected, 0 duplicates, one gap of 2,882 minutes that is the weekend closure (Fri 21:59 to Sun 22:01 UTC). Stored in `candles_history` with `source = get-candles/v2`.
- Not verified: whether `at` is in nanoseconds, retention beyond 7 days, and history for other active ids.

## Decision

No connection is made to IQ Option until the owner confirms in writing that automated access is
permitted for this use. Until then the provider adapter stays behind `MARKET_DATA_ENABLED=false`.

**Update (owner):** the owner has confirmed that the IQ Option terms permit this use. The clause text
itself was not read by the assistant, so the owner should keep the source document on record.
The protocol is still undocumented. Heartbeat and message formats must still be verified from
observed traffic before any live adapter is trusted.

## Required before enabling a live adapter

1. Read the current Terms and Conditions and record the clauses on automation, scraping and third-party software.
2. Obtain written confirmation from the provider, or switch to a licensed data source.
3. Record the heartbeat and reconnect behaviour from the verified protocol. Do not impose intervals arbitrarily.
4. Confirm that OTC instruments are available from a verifiable source. Without one they are reported as UNVERIFIED.
5. Rotate any session credential that has been pasted into chat or shared outside `.env`.
