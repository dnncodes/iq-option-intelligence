import asyncio
import json

import pytest
import websockets

from app.market.catalogue import EUR_USD
from app.market.iq_adapter import AdapterState, IQLiveAdapter, parse_catalogue
from app.market.reconnect import BackoffPolicy, CircuitBreaker

T = 1797609000


def candle_frame(second, active_id=EUR_USD.active_id, size=1):
    return json.dumps({
        "name": "candle-generated",
        "msg": {
            "active_id": active_id, "size": size, "at": second * 1000, "from": second,
            "to": second + 1, "open": 1.06745, "close": 1.06745, "min": 1.06740,
            "max": 1.06748, "volume": 3, "phase": "closed",
        },
    })


def fast_backoff():
    return BackoffPolicy(base_seconds=0.01, max_seconds=0.02)


async def _serve(handler):
    return await websockets.serve(handler, "127.0.0.1", 0)


def _endpoint(server):
    port = server.sockets[0].getsockname()[1]
    return f"ws://127.0.0.1:{port}"


async def _auth_then_subscribe(ws, confirm=True):
    raw = await ws.recv()
    req = json.loads(raw)
    assert req["name"] == "authenticate"
    assert req["msg"]["ssid"]  # session value is sent, never logged here
    await ws.send(json.dumps({"name": "authenticated", "msg": confirm, "client_session_id": "t"}))
    if confirm:
        await ws.recv()  # subscribeMessage


async def _wait_for(predicate, timeout=5.0):
    end = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < end:
        if predicate():
            return True
        await asyncio.sleep(0.02)
    return False


def test_refuses_to_start_when_disabled():
    with pytest.raises(RuntimeError):
        IQLiveAdapter("ws://127.0.0.1:1", "s", [1861], enabled=False)


async def test_happy_path_receives_bars_for_subscribed_id():
    async def handler(ws):
        await _auth_then_subscribe(ws)
        for i in range(10):
            await ws.send(candle_frame(T + i))
        await ws.wait_closed()

    server = await _serve(handler)
    try:
        adapter = IQLiveAdapter(_endpoint(server), "test-session-value", [EUR_USD.active_id],
                                enabled=True, backoff=fast_backoff(), stall_seconds=5)
        task = asyncio.create_task(adapter.run())
        assert await _wait_for(lambda: adapter.bars_received >= 10)
        assert adapter.state == AdapterState.LIVE
        adapter.stop()
        await asyncio.wait_for(task, 5)
        assert adapter.state == AdapterState.STOPPED
        assert adapter.stores[EUR_USD.active_id].get(T + 9) is not None
        assert adapter.queue.qsize() == 10
    finally:
        server.close()
        await server.wait_closed()


async def test_auth_failure_is_not_retried():
    connections = []

    async def handler(ws):
        connections.append(1)
        await _auth_then_subscribe(ws, confirm=False)

    server = await _serve(handler)
    try:
        adapter = IQLiveAdapter(_endpoint(server), "bad-session", [EUR_USD.active_id],
                                enabled=True, backoff=fast_backoff())
        await asyncio.wait_for(adapter.run(), 5)
        assert adapter.state == AdapterState.AUTH_FAILED
        assert len(connections) == 1
    finally:
        server.close()
        await server.wait_closed()


async def test_reconnects_after_the_server_drops_the_socket():
    connections = []

    async def handler(ws):
        connections.append(1)
        await _auth_then_subscribe(ws)
        if len(connections) == 1:
            await ws.send(candle_frame(T))
            await ws.close()
            return
        for i in range(5):
            await ws.send(candle_frame(T + 10 + i))
        await ws.wait_closed()

    server = await _serve(handler)
    try:
        adapter = IQLiveAdapter(_endpoint(server), "s", [EUR_USD.active_id],
                                enabled=True, backoff=fast_backoff(), stall_seconds=5)
        task = asyncio.create_task(adapter.run())
        assert await _wait_for(lambda: adapter.bars_received >= 6)
        assert adapter.reconnects >= 1
        adapter.stop()
        await asyncio.wait_for(task, 5)
    finally:
        server.close()
        await server.wait_closed()


async def test_circuit_opens_when_the_server_always_refuses():
    async def handler(ws):
        await ws.close()  # drop before any auth reply

    server = await _serve(handler)
    try:
        adapter = IQLiveAdapter(_endpoint(server), "s", [EUR_USD.active_id], enabled=True,
                                backoff=fast_backoff(), breaker=CircuitBreaker(max_failures=3))
        await asyncio.wait_for(adapter.run(), 5)
        assert adapter.state == AdapterState.CIRCUIT_OPEN
    finally:
        server.close()
        await server.wait_closed()


async def test_bad_and_unsubscribed_frames_are_counted_not_stored():
    async def handler(ws):
        await _auth_then_subscribe(ws)
        await ws.send(candle_frame(T, size=60))          # wrong size
        await ws.send(candle_frame(T + 1, active_id=999))  # not subscribed
        await ws.send("not json")
        await ws.send(candle_frame(T + 2))                 # good
        await ws.wait_closed()

    server = await _serve(handler)
    try:
        adapter = IQLiveAdapter(_endpoint(server), "s", [EUR_USD.active_id],
                                enabled=True, backoff=fast_backoff(), stall_seconds=5)
        task = asyncio.create_task(adapter.run())
        assert await _wait_for(lambda: adapter.bars_received >= 1)
        adapter.stop()
        await asyncio.wait_for(task, 5)
        assert adapter.frames_rejected == 3
        assert adapter.bars_received == 1
    finally:
        server.close()
        await server.wait_closed()


def test_catalogue_parsing_flattens_sections_by_id():
    msg = {
        "binary": {"actives": {"1861": {"id": 1861, "name": "front.EURUSD-op", "enabled": True, "is_suspended": False}}},
        "turbo": {"actives": {"1861": {"id": 1861, "name": "front.EURUSD-op", "enabled": True, "is_suspended": False},
                              "76": {"id": 76, "name": "front.EURUSD-OTC", "enabled": True, "is_suspended": True}}},
        "blitz": {"actives": {}},
    }
    entries = parse_catalogue(msg)
    assert [e.active_id for e in entries] == [76, 1861]
    eur = next(e for e in entries if e.active_id == 1861)
    assert eur.name == "front.EURUSD-op" and eur.section == "binary"
    assert next(e for e in entries if e.active_id == 76).is_suspended is True
