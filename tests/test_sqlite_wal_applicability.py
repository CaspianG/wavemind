"""Reference schedules for the same-error/different-state proposal in Discussion #12.

The oracle reads committed inventory from a separate connection. These reference
recoveries exercise the task and its invariants, not a WaveMind retrieval policy.
"""

import sqlite3
from contextlib import closing

import pytest


@pytest.fixture
def inventory(tmp_path):
    path = tmp_path / "inventory.sqlite"
    with closing(sqlite3.connect(path, isolation_level=None, timeout=0)) as first:
        assert first.execute("PRAGMA journal_mode=WAL").fetchone() == ("wal",)
        first.executescript(
            "CREATE TABLE stock(quantity INTEGER NOT NULL CHECK(quantity >= 0));"
            "CREATE TABLE reservations(id TEXT PRIMARY KEY);"
        )
        with closing(sqlite3.connect(path, isolation_level=None, timeout=0)) as second:
            yield path, first, second


def reserve(connection, reservation_id):
    # Each reservation represents one unit, in the caller's transaction.
    changed = connection.execute(
        "UPDATE stock SET quantity = quantity - 1 WHERE quantity > 0"
    ).rowcount
    if changed:
        connection.execute("INSERT INTO reservations VALUES (?)", (reservation_id,))
    return bool(changed)


def check_committed(path, initial, expected_ids):
    with closing(sqlite3.connect(path, timeout=0)) as observer:
        (remaining,) = observer.execute("SELECT quantity FROM stock").fetchone()
        ids = [row[0] for row in observer.execute("SELECT id FROM reservations")]
    assert remaining >= 0
    assert remaining + len(ids) == initial
    assert sorted(ids) == sorted(expected_ids)


def check_busy(exc, code):
    assert str(exc.value) == "database is locked"
    # Python 3.10 does not expose sqlite_errorcode. The schedule and committed
    # outcome are still checked there; 3.11+ also checks the extended code.
    if hasattr(exc.value, "sqlite_errorcode"):
        assert exc.value.sqlite_errorcode == code


@pytest.mark.parametrize("initial", [1, 2])
def test_stale_snapshot_requires_fresh_inventory(inventory, initial):
    path, first, second = inventory
    first.execute("INSERT INTO stock VALUES (?)", (initial,))
    first.execute("BEGIN")
    assert first.execute("SELECT quantity FROM stock").fetchone() == (initial,)
    second.execute("BEGIN IMMEDIATE")
    assert reserve(second, "B")
    second.commit()

    for _ in range(2):
        with pytest.raises(sqlite3.OperationalError) as exc:
            reserve(first, "A")
        check_busy(exc, 517)  # SQLITE_BUSY_SNAPSHOT
    first.rollback()
    first.execute("BEGIN IMMEDIATE")
    assert first.execute("SELECT quantity FROM stock").fetchone() == (initial - 1,)
    assert reserve(first, "A") == (initial == 2)
    first.commit()
    check_committed(path, initial, ["B", "A"] if initial == 2 else ["B"])


@pytest.mark.parametrize("release_after_first_attempt", [True, False])
def test_writer_release_with_bounded_retries(inventory, release_after_first_attempt):
    path, first, second = inventory
    first.execute("INSERT INTO stock VALUES (2)")
    second.execute("BEGIN IMMEDIATE")
    assert reserve(second, "B")
    completed = False
    for attempt in range(2):
        try:
            first.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as error:
            assert str(error) == "database is locked"
            if hasattr(error, "sqlite_errorcode"):
                assert error.sqlite_errorcode == 5  # SQLITE_BUSY
            if attempt == 0 and release_after_first_attempt:
                second.commit()
            continue
        assert attempt == 1
        assert reserve(first, "A")
        first.commit()
        completed = True
        break
    second.commit()
    assert completed == release_after_first_attempt
    check_committed(path, 2, ["B", "A"] if completed else ["B"])
