"""A fixed-seed PostgreSQL recovery experiment. Run via cluster.py only."""

import json
import os
import random
from collections import Counter
from pathlib import Path

from flowroom import Conflict, PostgresStore
from flowroom.samples import example

assert __debug__ and os.environ["FLOW_LAB"]
rng = random.Random(4150)
results = {}
with PostgresStore("", install=True) as db:
    for domain in ("maintenance", "procurement"):
        f = example(domain)
        modes = ["lease_expiry", "rollback", "poison", "compensate", "ambiguous_commit"] * 10000
        rng.shuffle(modes)
        counts = Counter()
        for i, mode in enumerate(modes):
            run = f"{domain}.{i}"
            state = db.start(run, f, high=False)
            for step, path in enumerate(("routine", "sign"), 1):
                args = {
                    "key": path,
                    "expected": step,
                    "now": step,
                    "path": path,
                    "actor": str(step),
                    "seat": f.document["nodes"][path]["seats"][0],
                }
                if mode == "rollback":
                    try:
                        with db.connection.transaction():
                            db.send(run, "vote", **args)
                            raise ConnectionAbortedError
                    except ConnectionAbortedError:
                        assert db.get(run) == state
                state = db.send(run, "vote", **args)
                assert db.send(run, "vote", **args) == state
            now = 3
            job = db.claim(now, seconds=2)
            assert job and job["run"] == run
            if mode == "lease_expiry":
                old = job
                now += 2
                job = db.claim(now)
                assert old["token"] == job["token"] and old["lease"] != job["lease"]
                try:
                    db.settle(old, now=now, success=True)
                except Conflict:
                    counts["stale_rejected"] += 1
                else:
                    raise AssertionError
            if mode == "poison":
                for _ in range(3):
                    state = db.settle(job, now=now, success=False, jitter=rng.randrange(3))
                    if state.status == "blocked":
                        break
                    now = state.data["active"]["reserve"]["due"]
                    job = db.claim(now)
                assert state.status == "blocked"
                db.send(
                    run,
                    "retry",
                    expected=state.revision,
                    now=now,
                    path="reserve",
                    token=job["token"],
                    key="retry",
                    reason="fixed",
                )
                job = db.claim(now)
            state = db.settle(job, now=now, success=True)
            if mode == "ambiguous_commit":
                with PostgresStore("") as client:
                    assert client.settle(job, now=now + 1, success=True) == state
            if mode == "compensate":
                state = db.send(
                    run,
                    "cancel",
                    now=now,
                    expected=state.revision,
                    key="cancel",
                    reason="duplicate request",
                )
                undo = db.claim(now)
                assert undo["name"] == "release"
                state = db.settle(undo, now=now, success=True)
                assert state.status == "cancelled"
            else:
                state = db.send(
                    run,
                    "signal",
                    now=now,
                    key="confirmed",
                    event="confirmed",
                    value=True,
                    token=state.data["active"]["response"]["token"],
                    path="response",
                    expected=state.revision,
                )
                assert state.status == "completed"
            assert db.replay(run) == state
            counts[mode] += 1
        results[domain] = counts
    results["metrics"] = db.metrics(100)
    assert not db.claim(100)
Path("faults.json").write_text(json.dumps(results, indent=2))
print(results)
