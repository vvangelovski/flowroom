# Check a rolling deployment

A worker that can deliver a reservation also needs to understand its reversal. Preflight checks the version and handler sets that the host reports. The scheduler must enforce the resulting placement.

## Describe a worker

Use the same integer UTC clock for worker samples and the preflight. The default skew tolerance is two seconds.

```python
from dataclasses import replace
from flowroom import Capability, preflight, reconnect, Store
from flowroom.samples import example

v1 = example()
worker = Capability(
    "east",
    "orders",
    frozenset({("maintenance", 1)}),
    frozenset({"reserve", "release"}),
    clock=50,
)
routes = {"orders": [v1]}
assert preflight([worker], routes, now=50)["safe"]
```

## Test a missing undo handler

Even if no case currently needs compensation, a worker should be ready for cancellation.

```python
limited = replace(worker, handlers=frozenset({"reserve"}))
report = preflight([limited], routes, now=50)
assert report["gaps"] == ["orders/maintenance@1"]
```

## Keep the old version available

Run this check against all deployed and in-flight versions, including cases waiting for messages.

```python
from flowroom import Flow

v2 = Flow.load(v1.document | {"version": 2})
routes["orders"].append(v2)
new = replace(worker, name="west", versions=worker.versions | {("maintenance", 2)})
assert preflight([worker, new], routes, now=51)["safe"]
assert not preflight([worker, new], routes, now=51, replicas=2)["safe"]
```

## Drain and recheck

Stop taking new leases before shutdown. Renew current leases or let them expire and reconcile with the external service.

```python
retiring = replace(worker, draining=True)
assert not preflight([retiring], routes, now=50)["safe"]
assert not preflight([new], routes, now=55)["safe"]
assert preflight([new], routes, now=55, tolerance=5)["safe"]
```

## Resolve a lost response

Reconnect with identical inputs and a durable key. Pick only the transient driver exceptions you can classify. The helper closes each connection and retries immediately.

```python
from tempfile import TemporaryDirectory
from pathlib import Path

with TemporaryDirectory() as root:
    dbfile = Path(root) / "recovery.db"
    calls = []

    def record(db):
        receipt = db.start("P7", v1, high=True)
        calls.append(receipt)
        if len(calls) == 1:
            raise ConnectionError("lost response")
        return receipt

    assert reconnect(lambda: Store(dbfile), record) == calls[0]
    assert len(calls) == 2
```

In a source checkout with PostgreSQL extras, run `python cluster.py replication` to exercise promotion after confirmed replay on the same machine. This drill neither fences a remote primary nor tests partition recovery. Never automate promotion with this lab script.
