# Inspect a running queue

Use aggregate counts for monitoring. Use audited, access-controlled case history for diagnosis. The dashboard includes workflow and lane names.

## Record a worker heartbeat

A worker can be alive while a queue is overdue. Check both signals.

```python
from flowroom import Dispatch, Store
from flowroom.operations import dashboard, read_only
from flowroom.samples import example

db = Store()
q = Dispatch(db, "night")
q.pulse("worker-7", 1)
q.publish("P7", example(), high=True, customer="private")
assert dashboard(db, now=10)["workers"][0]["stale"] == 0
```

## Count overdue seats

The panel offers three seats. A single review contributes three open assignments until a vote arrives.

```python
report = dashboard(db, now=86410)
assert report["deadlines"][0]["overdue_seats"] == 3
assert report["deadlines"][0]["oldest_seconds"] == 10
assert report["workers"][0]["stale"] == 1
```

## Check that timers are moving

Running the sweep is an operational action. The read-only dashboard never claims work.

```python
assert report["metrics"]["timer_ready"] == 1
db.sweep(86410)
assert db.get("P7").pending == ("escalate",)
assert dashboard(db, now=86410)["deadlines"] == []
```

## Keep payloads out of metrics

Workflow names should be stable and low-cardinality. Keep case identifiers out of lane names.

```python
import json

assert "private" not in json.dumps(report)
assert "P7" not in db.prometheus(86410)
db.close()
```

## Open a file in read-only mode

The path is selected at startup. No HTTP endpoint accepts a caller-provided database path.

```python
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as root:
    file = Path(root) / "operations.db"
    with Store(file) as logs:
        logs.start("r", example(), high=False)
    assert read_only(file, now=1)["metrics"]["runs"] == 1
```

Use `python -m flowroom ops cases.db 86410` for a point-in-time inspection at a supplied epoch. Use `python -m flowroom studio --database cases.db` and select Inspect and reuse → Live summary to sample current counts. Keep the loopback service private. The optional observe function accepts a host meter with synchronous gauges and a tracer with active spans. The host controls exporting.
