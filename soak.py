"""Continuous low-rate write and replay soak in a disposable local cluster."""

import json
import os
import resource
import sys
import time
from pathlib import Path
from uuid import uuid4

from flowroom import PostgresStore
from flowroom.samples import example

assert os.environ["FLOW_LAB"] and __debug__
seconds = int(sys.argv[1]) if len(sys.argv) > 1 else 14400
models = [example(), example("procurement")]

journal = Path("endurance.json")
sessions = json.loads(journal.read_text()) if journal.exists() else []
segment = {"id": uuid4().hex, "completed": 0, "elapsed": 0.0, "reconciled": False}
sessions.append(segment)


def save():
    segment.update(
        completed=count,
        elapsed=time.monotonic() - start,
        peak_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
    temp = journal.with_suffix(".tmp")
    with temp.open("w") as handle:
        json.dump(sessions, handle, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(journal)


start = time.monotonic()
count = 0
peaks = []
with PostgresStore("", install=True) as db:
    while time.monotonic() - start < seconds:
        before = time.monotonic()
        f = models[count % 2]
        key = str(count)
        db.start(key, f, high=False)
        for i, path in enumerate(("routine", "sign"), 1):
            args = {
                "path": path,
                "actor": str(i),
                "seat": f.document["nodes"][path]["seats"][0],
                "now": i,
                "key": str(i),
                "expected": i,
            }
            assert db.send(key, "vote", **args) == db.send(key, "vote", **args)
        job = db.claim(3)
        assert job["run"] == key
        state = db.settle(job, now=4, success=True)
        state = db.send(
            key,
            "signal",
            token=state.data["active"]["response"]["token"],
            path="response",
            event="confirmed",
            value=True,
            expected=state.revision,
            now=5,
            key="done",
        )
        assert state.status == "completed" and db.replay(key) == state
        count += 1
        if count % 100 == 0:
            save()
            peaks.append(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
            print(count, time.monotonic() - start, flush=True)
        time.sleep(max(0, 0.25 - (time.monotonic() - before)))
    assert db.metrics(7)["status_completed"] == count
    segment["reconciled"] = True
    save()
    Path("soak.json").write_text(
        json.dumps(
            {
                "completed": count,
                "elapsed_seconds": time.monotonic() - start,
                "peak_kib": peaks,
            },
            indent=2,
        )
    )
