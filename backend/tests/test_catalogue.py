import json
import sqlite3

import websockets
from fastapi.testclient import TestClient

from app.config import get_settings
from app.market.catalogue_sync import (
    canonical_symbol,
    list_instruments,
    name_hint,
    persist,
    read_instruments,
    rows_from,
)
from app.market.iq_adapter import CatalogueEntry
from app.market.scan import ERROR, LIVE, SILENT, persist_scans, scan_all, scan_batch
from app.storage.bars import SecondBarRepository

T = 1797609000


def entry(active_id, name, enabled=True, suspended=False, section="binary"):
    return CatalogueEntry(active_id=active_id, name=name, section=section,
                          enabled=enabled, is_suspended=suspended)


def mem_db():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    SecondBarRepository(conn)  # applies migrations, including the catalogue tables
    return conn


def test_canonical_symbol_strips_provider_prefix_only():
    assert canonical_symbol("front.EURUSD-op") == "EURUSD-op"
    assert canonical_symbol("EURUSD") == "EURUSD"


def test_name_hint_is_a_hint_not_a_category():
    assert name_hint("front.EURUSD-OTC") == "OTC_IN_NAME"
    assert name_hint("front.EURUSD-op") == "NO_OTC_IN_NAME"


def test_rows_skip_overlong_names_and_mark_availability():
    rows = rows_from([entry(1861, "front.EURUSD-op"),
                      entry(76, "front.EURUSD-OTC", suspended=True),
                      entry(9, "front." + "X" * 40)])
    assert [r.instrument_id for r in rows] == [1861, 76]
    assert rows[0].is_available is True
    assert rows[1].is_available is False


def test_persist_stores_unverified_category_and_is_idempotent():
    conn = mem_db()
    rows = rows_from([entry(1861, "front.EURUSD-op"), entry(76, "front.EURUSD-OTC")])
    persist(conn, rows)
    persist(conn, rows)  # second sync must not duplicate
    assert conn.execute("SELECT COUNT(*) FROM instruments").fetchone()[0] == 2
    cats = {r[0] for r in conn.execute("SELECT category FROM instruments")}
    assert cats == {"UNVERIFIED"}
    conn.close()


def test_list_instruments_joins_latest_scan():
    conn = mem_db()
    persist(conn, rows_from([entry(1861, "front.EURUSD-op"), entry(76, "front.EURUSD-OTC")]))
    persist_scans(conn, [], 15)  # no-op, must not fail
    conn.execute(
        "INSERT INTO candle_scans (instrument_id, scanned_at, window_seconds, frames, status) "
        "VALUES (1861, '2026-12-18T10:00:00', 15, 0, 'SILENT'), "
        "(1861, '2026-12-18T11:00:00', 15, 14, 'LIVE')")
    by_id = {r["instrument_id"]: r for r in list_instruments(conn)}
    assert by_id[1861]["last_status"] == "LIVE"
    assert by_id[1861]["last_frames"] == 14
    assert by_id[76]["last_status"] is None
    conn.close()


def test_read_instruments_is_empty_for_a_missing_database(tmp_path):
    assert read_instruments(f"sqlite:///{tmp_path / 'nope.db'}") == []


def test_api_instruments_endpoint_reads_the_database(tmp_path, monkeypatch):
    db = tmp_path / "cat.db"
    conn = sqlite3.connect(str(db), isolation_level=None)
    SecondBarRepository(conn)
    persist(conn, rows_from([entry(1861, "front.EURUSD-op")]))
    conn.close()
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db.as_posix()}")
    get_settings.cache_clear()
    from app.main import create_app
    body = TestClient(create_app()).get("/api/instruments").json()
    get_settings.cache_clear()
    assert [r["instrument_id"] for r in body] == [1861]
    assert body[0]["category"] == "UNVERIFIED"


# ---- scan against a fake server ----

async def _auth(ws):
    await ws.recv()
    await ws.send(json.dumps({"name": "authenticated", "msg": True}))


def _frame(active_id, second):
    return json.dumps({"name": "candle-generated", "msg": {
        "active_id": active_id, "size": 1, "from": second, "to": second + 1, "at": second,
        "open": 1.0, "close": 1.0, "min": 0.9, "max": 1.1, "volume": 1, "phase": "closed"}})


async def test_scan_counts_frames_per_symbol_and_marks_silent_ones():
    async def handler(ws):
        await _auth(ws)
        await ws.recv()  # subscribe 1861
        await ws.recv()  # subscribe 76
        for i in range(3):
            await ws.send(_frame(1861, T + i))
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        results = await scan_batch(f"ws://127.0.0.1:{port}", "s", [1861, 76], 1.0)
    finally:
        server.close()
        await server.wait_closed()
    by_id = {r.instrument_id: r for r in results}
    assert by_id[1861].status == LIVE and by_id[1861].frames == 3
    assert by_id[76].status == SILENT and by_id[76].frames == 0


async def test_scan_records_error_for_every_symbol_when_login_fails():
    async def handler(ws):
        await ws.recv()
        await ws.send(json.dumps({"name": "authenticated", "msg": False}))
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        results = await scan_batch(f"ws://127.0.0.1:{port}", "bad", [1861, 76], 0.5)
    finally:
        server.close()
        await server.wait_closed()
    assert all(r.status == ERROR for r in results)


async def test_scan_all_batches_and_keeps_order():
    seen_batches = []

    async def handler(ws):
        await _auth(ws)
        # Subscriptions arrive one per id; record the ids of this connection.
        ids = []
        for _ in range(2):
            msg = json.loads(await ws.recv())
            ids.append(msg["msg"]["params"]["routingFilters"]["active_id"])
        seen_batches.append(ids)
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        results = await scan_all(f"ws://127.0.0.1:{port}", "s", [1, 2, 3, 4],
                                 window_seconds=0.3, batch_size=2)
    finally:
        server.close()
        await server.wait_closed()
    assert [r.instrument_id for r in results] == [1, 2, 3, 4]
    assert len(seen_batches) == 2


async def test_scan_counts_distinct_prices_so_flat_symbols_are_visible():
    def frame(active_id, second, close):
        return json.dumps({"name": "candle-generated", "msg": {
            "active_id": active_id, "size": 1, "from": second, "to": second + 1, "at": second,
            "open": close, "close": close, "min": close, "max": close, "volume": 1,
            "phase": "closed"}})

    async def handler(ws):
        await _auth(ws)
        await ws.recv()
        await ws.recv()
        for i, close in enumerate([1.1, 1.1, 1.1, 1.2]):
            await ws.send(frame(1861, T + i, close))  # 2 distinct prices
        for i in range(3):
            await ws.send(frame(76, T + i, 2.5))      # flat: 1 distinct price
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        results = await scan_batch(f"ws://127.0.0.1:{port}", "s", [1861, 76], 1.0)
    finally:
        server.close()
        await server.wait_closed()
    by_id = {r.instrument_id: r for r in results}
    assert by_id[1861].distinct_closes == 2
    assert by_id[76].distinct_closes == 1
    assert by_id[76].status == LIVE  # frames arrive; the flatness is recorded, not hidden
