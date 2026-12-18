import asyncio
import json
import random
import sqlite3
import time

import websockets

from app.evaluation.replay import prepare, run, run_prepared
from app.market.candles import SecondBar
from app.market.catalogue import EUR_USD
from app.market.iq_adapter import AdapterState, IQLiveAdapter
from app.market.reconnect import BackoffPolicy, CircuitBreaker
from app.recorder import _settle
from app.storage.bars import SecondBarRepository

T = 1797609000


def candle_frame(second):
    return json.dumps({"name": "candle-generated", "msg": {
        "active_id": EUR_USD.active_id, "size": 1, "at": second * 1000, "from": second,
        "to": second + 1, "open": 1.06745, "close": 1.06745, "min": 1.06740,
        "max": 1.06748, "volume": 3, "phase": "closed"}})


def fast():
    return BackoffPolicy(base_seconds=0.01, max_seconds=0.02)


async def _wait_for(pred, timeout=8.0):
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        if pred():
            return True
        await asyncio.sleep(0.02)
    return False


async def _authenticate(ws):
    await ws.recv()
    await ws.send(json.dumps({"name": "authenticated", "msg": True}))
    await ws.recv()  # subscribeMessage


async def test_timesync_only_feed_is_treated_as_stalled_and_reconnects():
    connections = []

    async def handler(ws):
        connections.append(1)
        await _authenticate(ws)
        if len(connections) == 1:
            # Live socket, but only timeSync: the candle stream is frozen.
            while True:
                await ws.send(json.dumps({"name": "timeSync", "msg": int(time.time())}))
                await asyncio.sleep(0.1)
        for i in range(5):
            await ws.send(candle_frame(T + i))
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        adapter = IQLiveAdapter(f"ws://127.0.0.1:{port}", "s", [EUR_USD.active_id], enabled=True,
                                backoff=fast(), stall_seconds=1.0,
                                breaker=CircuitBreaker(max_failures=50))
        task = asyncio.create_task(adapter.run())
        assert await _wait_for(lambda: adapter.bars_received >= 5)
        assert adapter.reconnects >= 1
        adapter.stop()
        await asyncio.wait_for(task, 5)
    finally:
        server.close()
        await server.wait_closed()


async def test_non_json_login_reply_is_retried_not_fatal():
    connections = []

    async def handler(ws):
        connections.append(1)
        await ws.recv()  # authenticate
        if len(connections) == 1:
            await ws.send("this is not json")
            await ws.wait_closed()
            return
        await ws.send(json.dumps({"name": "authenticated", "msg": True}))
        await ws.recv()
        for i in range(3):
            await ws.send(candle_frame(T + i))
        await ws.wait_closed()

    server = await websockets.serve(handler, "127.0.0.1", 0)
    try:
        port = server.sockets[0].getsockname()[1]
        adapter = IQLiveAdapter(f"ws://127.0.0.1:{port}", "s", [EUR_USD.active_id], enabled=True,
                                backoff=fast(), breaker=CircuitBreaker(max_failures=50))
        task = asyncio.create_task(adapter.run())
        assert await _wait_for(lambda: adapter.bars_received >= 3)
        assert len(connections) >= 2
        assert adapter.state in (AdapterState.LIVE, AdapterState.RECONNECTING, AdapterState.CONNECTING)
        adapter.stop()
        await asyncio.wait_for(task, 5)
    finally:
        server.close()
        await server.wait_closed()


async def test_settle_logs_a_failed_task_instead_of_raising():
    async def boom():
        raise RuntimeError("feed failed")

    task = asyncio.create_task(boom())
    await asyncio.sleep(0)
    assert await _settle(task, "feed") is None


async def test_settle_gives_up_on_a_hung_task():
    async def hang():
        await asyncio.sleep(3600)

    task = asyncio.create_task(hang())
    assert await _settle(task, "feed", timeout=0.1) is None


def _db_with_walk(seconds, seed):
    conn = sqlite3.connect(":memory:", isolation_level=None)
    repo = SecondBarRepository(conn)
    rng = random.Random(seed)  # noqa: S311 - synthetic test data, not security
    price, bars = 1.0, []
    for i in range(seconds):
        new = price + rng.uniform(-0.0005, 0.0005)
        bars.append(SecondBar(active_id=1861, second=T + i, open=round(price, 6),
                              high=round(max(price, new) + 0.0001, 6),
                              low=round(min(price, new) - 0.0001, 6), close=round(new, 6),
                              volume=None, phase="closed"))
        price = new
    repo.upsert_many(bars)
    return conn


def test_shared_load_gives_the_same_report_as_a_fresh_run():
    conn = _db_with_walk(seconds=6000, seed=11)
    fresh = run(conn, 1861)
    shared = run_prepared(prepare(conn, 1861))
    assert fresh == shared
    assert fresh.signals > 0  # the comparison is meaningful only if signals exist
    conn.close()


def test_empty_database_gives_empty_report_without_error():
    conn = sqlite3.connect(":memory:", isolation_level=None)
    SecondBarRepository(conn)
    assert prepare(conn, 1861) is None
    assert run(conn, 1861).signals == 0
    conn.close()
