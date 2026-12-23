import asyncio
import sqlite3

import pytest

from app.market.candles import SecondBar
from app.storage.bars import SecondBarRepository, persist_bars

T = 1797609000


def bar(second, o=1.0, h=1.2, lo=0.9, c=1.1, active_id=1861, volume=None):
    return SecondBar(active_id=active_id, second=second, open=o, high=h, low=lo, close=c,
                     volume=volume, phase="closed")


@pytest.fixture
def repo(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "bars.db"), isolation_level=None)
    yield SecondBarRepository(conn)
    conn.close()


def test_upsert_keeps_latest_for_same_second(repo):
    repo.upsert_many([bar(T, c=1.05)])
    repo.upsert_many([bar(T, c=1.07)])
    assert repo.count(1861) == 1
    assert repo.bars(1861, T, T + 1)[0].close == 1.07


def test_batch_with_duplicates_inside_one_call(repo):
    repo.upsert_many([bar(T, c=1.01), bar(T, c=1.02), bar(T + 1)])
    assert repo.count(1861) == 2
    assert repo.bars(1861, T, T + 1)[0].close == 1.02


def test_range_read_is_half_open_and_ordered(repo):
    repo.upsert_many([bar(T + 2), bar(T), bar(T + 1), bar(T + 3)])
    got = [b.second for b in repo.bars(1861, T, T + 3)]
    assert got == [T, T + 1, T + 2]


def test_instruments_are_stored_separately(repo):
    repo.upsert_many([bar(T, active_id=1861), bar(T, active_id=76)])
    assert repo.count(1861) == 1
    assert repo.count(76) == 1


def test_schema_rejects_inconsistent_ohlc(repo):
    with pytest.raises(sqlite3.IntegrityError):
        repo.upsert_many([bar(T, h=1.0, c=1.1)])  # high below close


def test_migrations_are_applied_once(tmp_path):
    conn = sqlite3.connect(str(tmp_path / "again.db"), isolation_level=None)
    SecondBarRepository(conn)
    SecondBarRepository(conn)  # second open must not fail or re-apply
    names = [r[0] for r in conn.execute("SELECT name FROM schema_migrations ORDER BY name")]
    assert names == ["0002_second_bars.sql", "0003_catalogue.sql", "0004_scan_quality.sql",
                     "0005_telegram_deliveries.sql", "0006_candles_history.sql",
                     "0007_paper_trading.sql", "0008_delivery_status.sql", "0009_shadow_trades.sql", "0010_advisory_cadence.sql",
                     "schema.sql"]
    conn.close()


class _FakeAdapter:
    def __init__(self):
        self.queue = asyncio.Queue()


async def test_persist_loop_drains_queue_on_stop(repo):
    adapter = _FakeAdapter()
    stop = asyncio.Event()
    for i in range(25):
        adapter.queue.put_nowait(bar(T + i))
    task = asyncio.create_task(persist_bars(adapter, repo, stop, batch_size=10, flush_seconds=0.05))
    await asyncio.sleep(0.2)
    stop.set()
    written = await asyncio.wait_for(task, 5)
    assert written == 25
    assert repo.count(1861) == 25
    assert adapter.queue.empty()


class _FlakyRepo:
    """Fails the first `failures` writes the way a locked database does, then works."""

    def __init__(self, failures):
        self.failures, self.calls, self.stored = failures, 0, []

    def upsert_many(self, bars):
        self.calls += 1
        if self.calls <= self.failures:
            raise sqlite3.OperationalError("database is locked")
        self.stored.extend(bars)
        return len(bars)


class _Adapter:
    def __init__(self):
        self.queue = asyncio.Queue()


def _bar(second):
    return SecondBar(active_id=1, second=second, open=1.0, high=1.0, low=1.0, close=1.0,
                     volume=None, phase="closed")


async def test_a_locked_database_does_not_kill_the_writer_or_lose_bars(monkeypatch):
    import app.storage.bars as bars_module

    monkeypatch.setattr(bars_module, "RETRY_SECONDS", 0.05)
    adapter, repo, stop = _Adapter(), _FlakyRepo(failures=2), asyncio.Event()
    task = asyncio.create_task(persist_bars(adapter, repo, stop, batch_size=1, flush_seconds=0.01))
    for s in range(5):
        adapter.queue.put_nowait(_bar(s))
    await asyncio.sleep(1.0)
    assert not task.done(), "the writer must survive a locked database"
    stop.set()
    assert await task == 5
    assert sorted(b.second for b in repo.stored) == [0, 1, 2, 3, 4]
    assert repo.calls > 2


async def test_unstored_bars_are_capped_so_an_outage_cannot_exhaust_memory(monkeypatch):
    import app.storage.bars as bars_module

    monkeypatch.setattr(bars_module, "MAX_BUFFERED_BARS", 10)
    monkeypatch.setattr(bars_module, "RETRY_SECONDS", 0.01)
    adapter, repo, stop = _Adapter(), _FlakyRepo(failures=10**9), asyncio.Event()
    task = asyncio.create_task(persist_bars(adapter, repo, stop, batch_size=1, flush_seconds=0.01))
    for s in range(50):
        adapter.queue.put_nowait(_bar(s))
    await asyncio.sleep(0.5)
    stop.set()
    assert await task == 0 and not task.cancelled()
