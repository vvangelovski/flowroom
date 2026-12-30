"""Fault drills restricted to an isolated local cluster created by cluster.py."""

import json
import os
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from threading import Barrier

import psycopg

from flowroom import Conflict, PostgresStore, reconnect
from flowroom.samples import example

root = Path(os.environ["FLOW_LAB"])
assert __debug__ and os.environ["PGHOST"] == "127.0.0.1"
with PostgresStore("", install=True) as s:
    assert Path(s.connection.execute("SHOW data_directory").fetchone()[0]) == root / "pg"
    barrier = Barrier(2)

    def conflict(i):
        called = 0

        def run(c):
            nonlocal called
            called += 1
            with c.connection.transaction():
                c.connection.execute("SET LOCAL deadlock_timeout='100ms'")
                c.connection.execute("SELECT pg_advisory_xact_lock(%s)", (i,))
                if called == 1:
                    barrier.wait(10)
                c.connection.execute("SELECT pg_advisory_xact_lock(%s)", (1 - i,))
            return called

        return reconnect(
            lambda: PostgresStore(""),
            run,
            transient=(psycopg.errors.DeadlockDetected,),
            attempts=2,
        )

    with ThreadPoolExecutor(2) as pool:
        attempts = sorted(pool.map(conflict, range(2)))
    assert attempts == [1, 2]
    results = {"deadlock_attempts": attempts}
    for d in ["maintenance", "procurement"]:
        f = example(d)
        initial = s.start(d, f, now=10, high=False)
        args = {
            "actor": "A",
            "path": "routine",
            "seat": f.document["nodes"]["routine"]["seats"][0],
            "key": "v",
            "expected": 1,
        }
        try:
            s.send(d, "vote", now=9, **args)
        except Conflict:
            pass
        else:
            raise AssertionError
        assert s.replay(d) == initial
        after = s.send(d, "vote", now=11, **args)
        for sql in [
            "DELETE FROM events WHERE run=%s AND revision=1",
            "UPDATE events SET body='{}' WHERE run=%s AND revision=2",
        ]:
            with s.connection.transaction(force_rollback=True):
                s.connection.execute(sql, (d,))
                try:
                    s.replay(d)
                except (ValueError, KeyError):
                    pass
                else:
                    raise AssertionError("Corruption undetected")
            assert after == s.replay(d)
        results[d] = {"clock_regression": True, "corrupt": True, "missing": True}
    limit = int(s.connection.execute("SHOW max_connections").fetchone()[0])
    assert limit <= 100
    with ExitStack() as stack:
        for n in range(limit + 1):
            try:
                stack.enter_context(psycopg.connect("", connect_timeout=3))
            except psycopg.OperationalError as error:
                assert "too many clients" in str(error).lower()
                results["capacity"] = n
                break
        else:
            raise AssertionError
    with PostgresStore("") as recovered:
        assert recovered.replay(d) == after
Path("resilience.json").write_text(json.dumps(results, indent=2))
print(results)
