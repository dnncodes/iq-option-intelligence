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
