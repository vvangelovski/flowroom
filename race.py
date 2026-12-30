"""Contested commands and matched batch creation on a disposable PostgreSQL cluster."""

import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from flowroom import Conflict, PostgresStore
from flowroom.samples import example

assert os.environ["FLOW_LAB"] and __debug__


def experiment(domain):
    model = example(domain)
    seat = model.document["nodes"]["routine"]["seats"][0]
    result = {}
    with PostgresStore("", install=True) as db:
        times = {"single": [], "bulk": []}
        for repeat in range(6):
            for mode in list(times)[:: 1 if repeat % 2 else -1]:
                prefix = f"{domain}{mode}-{repeat}-"
                rows = [(prefix + str(i), {"high": bool(i % 2)}) for i in range(500)]
                start = time.monotonic()
                if mode == "single":
                    states = [db.start(run, model, **facts) for run, facts in rows]
                else:
                    states = list(db.bulk(model, rows))
                elapsed = time.monotonic() - start
                if repeat:
                    times[mode].append(elapsed)
                assert all(
                    s == model.start(**row[1]) for row, s in zip(rows, states, strict=True)
                )
                assert db.replay(rows[-1][0]) == states[-1]
                if mode == "bulk" and repeat == 0:
                    assert list(db.bulk(model, rows)) == states
        result["times"] = times
        result["speedup"] = statistics.median(times["single"]) / statistics.median(
            times["bulk"]
        )
        result["workers"] = {}
        for workers in [1, 4, 8, 16, 32, 64]:
            rounds = 100 if workers == 1 else 84
            rows = [(f"{domain}race-{workers}-{i}", {"high": False}) for i in range(rounds)]
            assert len(list(db.bulk(model, rows))) == rounds
            barrier = Barrier(workers, timeout=30)

            def race(i, barrier=barrier, rows=rows):
                wins = 0
                values = []
                with PostgresStore("") as client:
                    client.register(model)
                    for run, _ in rows:
                        barrier.wait()
                        start = time.monotonic()
                        try:
                            client.send(
                                run,
                                "vote",
                                expected=1,
                                key=str(i),
                                actor=str(i),
                                seat=seat,
                                path="routine",
                                now=1,
                            )
                            wins += 1
                        except Conflict:
                            pass
                        values.append(1000 * (time.monotonic() - start))
                return wins, values

            start = time.monotonic()
            with ThreadPoolExecutor(workers) as pool:
                results = list(pool.map(race, range(workers)))
            elapsed = time.monotonic() - start
            assert sum(w for w, _ in results) == rounds
            assert all(db.replay(k).revision == 2 for k, _ in rows)
            dist = sorted(t for _, arr in results for t in arr)
            result["workers"][workers] = {
                "seconds": elapsed,
                "attempts": len(dist),
                "winners": rounds,
                "latency_ms": statistics.quantiles(dist, n=100)[49::1][:1]
                + [statistics.quantiles(dist, n=100)[i] for i in (94, 98)],
            }
        print(domain, result, flush=True)
    return result


Path("race.json").write_text(
    json.dumps({n: experiment(n) for n in ("maintenance", "procurement")}, indent=2)
)
