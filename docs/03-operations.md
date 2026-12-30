# Timers, retries and compensation

## Catch up after downtime

A deadline becomes eligible at its exact timestamp. Expired human actions are rejected even before the worker performs the transition. A sweep advances the currently due steps. A new relative delay begins when the sweep handles the previous step.

```python
from flowroom import Flow, Store, Conflict, delay, effect, end, wait
from flowroom.samples import example

with Store() as db:
    db.start("press", example(), now=100, high=True)
    assert db.sweep(86499) == []
    assert db.sweep(86500) == ["press"]
    assert db.sweep(86500) == []
    assert db.get("press").pending == ("escalate",)
```

## Recover a crashed worker

Write a handler that accepts a run ID and token. Use their pair as the destination's idempotency key. A new lease can claim the same effect after a worker disappears.

```python
shipping = Flow("shipping", 1, "book", book=effect("book", "done", attempts=2), done=end())
with Store() as db:
    db.start("order", shipping, now=10)
    old = db.claim(10, seconds=5)
    assert db.claim(14) is None
    new = db.claim(15, seconds=5)
    assert old["token"] == new["token"] and old["lease"] != new["lease"]
    try:
        db.settle(old, now=16, success=True)
    except Conflict:
        assert db.get("order").status == "running"
    else:
        raise AssertionError("Expired lease accepted")
    assert db.settle(new, now=16, success=True).status == "completed"
```

The handler may finish just before the process dies. Recovery can then deliver the same request again. Flowroom cannot guarantee exactly-once effects in another system. Lease expiration permits redelivery. Only explicit failure settlements consume the retry budget.

## Block and resume

```python
from flowroom.worker import work_once

seen = []
handlers = {"book": lambda run, token: seen.append((run, token))}
with Store() as db:
    db.start("order", shipping, now=0)
    first = db.claim(0)
    db.settle(first, now=0, success=False)
    assert db.claim(0) is None
    second = db.claim(1)
    stopped = db.settle(second, now=1, success=False)
    assert stopped.status == "blocked"
    db.send(
        "order",
        "retry",
        key="retry-1",
        expected=stopped.revision,
        now=2,
        path="book",
        token=first["token"],
        reason="Account fixed",
    )
    assert work_once(db, handlers, clock=lambda: 2)
    assert seen == [("order", first["token"])]
    assert db.replay("order").status == "completed"
```

Failures wait one, two, four and then successive powers of two seconds between attempts. A retry resets the failure count. While blocked, ordinary votes, signals and timers pause. Other eligible parallel effects may still settle. Use work_once in a supervised scheduler or use serve with stop and on_error callbacks in a dedicated process. Run one Store per worker thread. An unhandled handler exception is recorded as failure when the lease is valid, then propagated. Provide an on_error function that logs and alerts without exposing sensitive payloads.

## Cancel and unwind

```python
order = Flow(
    "orders",
    1,
    "budget",
    budget=effect("reserve_budget", "stock", undo="release_budget"),
    stock=effect("hold_stock", "confirm", undo="return_stock"),
    confirm=wait("received", "done"),
    done=end(),
)
with Store() as db:
    db.start("42", order)
    for name in ("reserve_budget", "hold_stock"):
        job = db.claim(0)
        assert job["name"] == name
        state = db.settle(job, now=0, success=True)
    cancel = db.send(
        "42", "cancel", key="void", now=1, expected=state.revision, reason="Supplier withdrew"
    )
    assert cancel.status == "compensating"
    for name in ("return_stock", "release_budget"):
        job = db.claim(2)
        assert job["name"] == name
        db.settle(job, now=2, success=True)
    assert db.replay("42").status == "cancelled"
```

Only successful effects with undo names enter the compensation stack. The order follows acknowledgements in reverse. A compensating handler receives its own new token. Use the case ID and your reservation ledger to identify the resource to reverse. Reconcile outstanding leases before cancellation. Compensation can fail and require an operator retry. A completed run is terminal. Model later returns as new workflows.
