"""Reply waiting shared by the catalogue fetch and the history backfill. No network is used."""

import asyncio
import json

import pytest

from app.market.backfill import candles_from_reply
from app.market.iq_adapter import initialization_from_reply, wait_for_reply


class FakeWs:
    """Replays scripted frames; once they run out, recv() never returns."""

    def __init__(self, frames):
        self._frames = list(frames)

    async def recv(self):
        if self._frames:
            return self._frames.pop(0)
        await asyncio.sleep(3600)


def accept_name(raw):
    obj = json.loads(raw)
    return obj if obj.get("name") == "wanted" else None


def test_returns_the_first_accepted_frame_and_skips_the_rest():
    ws = FakeWs(["junk", '{"name": "other"}', '{"name": "wanted", "n": 1}'])
    result = asyncio.run(wait_for_reply(ws, lambda raw: accept_name(raw) if raw != "junk" else None,
                                        timeout=1.0, what="wanted"))
    assert result == {"name": "wanted", "n": 1}


def test_overall_deadline_applies_even_when_unrelated_frames_keep_arriving():
    class Chatter:
        async def recv(self):
            await asyncio.sleep(0.01)
            return '{"name": "timeSync"}'

    with pytest.raises(TimeoutError, match="no wanted reply"):
        asyncio.run(wait_for_reply(Chatter(), accept_name, timeout=0.2, what="wanted"))


def test_silent_socket_times_out():
    with pytest.raises(TimeoutError):
        asyncio.run(wait_for_reply(FakeWs([]), accept_name, timeout=0.05, what="wanted"))


def test_initialization_reply_becomes_catalogue_entries():
    raw = json.dumps({"name": "initialization-data", "msg": {"binary": {"actives": {
        "1861": {"id": 1861, "name": "front.EURUSD-op", "enabled": True, "is_suspended": False}}}}})
    entries = initialization_from_reply(raw)
    assert [e.active_id for e in entries] == [1861]
    assert entries[0].section == "binary"


def test_initialization_skips_non_json_and_other_names():
    assert initialization_from_reply("not json") is None
    assert initialization_from_reply('{"name": "candles", "msg": {}}') is None


def test_initialization_with_non_object_body_is_a_protocol_error():
    with pytest.raises(ValueError):
        initialization_from_reply('{"name": "initialization-data", "msg": "oops"}')


def test_candles_reply_is_accepted_through_the_shared_waiter():
    ws = FakeWs(['{"name": "candles", "request_id": "bf9", "msg": {"candles": [{"from": 5}]}}'])
    result = asyncio.run(wait_for_reply(ws, lambda raw: candles_from_reply(raw, "bf9"),
                                        timeout=1.0, what="candles"))
    assert result == [{"from": 5}]
