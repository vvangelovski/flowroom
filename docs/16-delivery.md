# Operate a delivery queue

An effect is a durable request for an external action. Flowroom records the effect and its wake-up in the same transaction as the state change. The handler runs outside that transaction.

## Define a delivery

Use a named handler with a finite failure budget.

```python
from flowroom import Dispatch, Flow, Store, effect, end

book = Flow("stock", 1, "send", send=effect("reserve", "done", attempts=2), done=end())
db = Store()
q = Dispatch(db, "parts")
assert q.lane == "parts"
```

## Route atomically

Publish starts the case and records its lane together. The default poller ignores named lanes.

```python
q.publish("pump", book, now=1)
q.publish("valve", book, priority=10, now=2)
assert db.claim(3) is None
```

## Prioritize ready work

Claims only consider ready jobs. Ordering subtracts up to 60 seconds from the ready time, so old work can outrank new arrivals.

```python
job = q.claim(3, lease=5)
assert job["run"] == "valve"
db.renew(job, now=5, seconds=10)
assert db.metrics(9)["active_leases"] == 1
```

## Deduplicate delivery

Use a durable unique constraint at the destination in production. Claim identifiers change on redelivery.

Pass the original job unchanged to settle, including on retries after a lost response. The activation token must be a positive integer. A Boolean or floating-point value equal to that integer now raises Conflict even when a settlement receipt exists. Preserve integer types in queues and serializers. Existing receipts need no conversion. If a retry conflicts, reconcile against the original claim and receiver record before trying again.

```python
sent = set()
sent.add((job["run"], job["token"]))
assert db.reconcile("valve", now=10, delivered=lambda r, t: (r, t) in sent)[0]["delivered"]
assert db.settle(job, now=10, success=True).status == "completed"
assert len(sent) == 1
```

## Monitor the poller

A pulse records the worker's last poll. A long-running handler needs its own heartbeat strategy.

```python
q.pulse("north-1", 11)
assert q.stale(12) == ["north-1"]
assert q.stale(11) == []
```

## Handle temporary failure

Retry uses exponential delay plus optional whole-second jitter. The sampled jitter is recorded for replay.

```python
def unavailable(run, token):
    raise OSError("stock offline")


for now in (12, 20):
    try:
        q.work("north-1", {"reserve": unavailable}, clock=lambda: now, jitter=2)
    except OSError:
        pass
assert db.replay("pump").status == "blocked"
```

## Inspect exhausted work

Blocked cases serve as dead letters. First reconcile with the destination. Retry uses the existing activation.

```python
assert q.blocked() == ["pump"]
s = db.get("pump")
token = s.data["active"]["send"]["token"]
db.send(
    "pump",
    "retry",
    expected=s.revision,
    key="retry1",
    now=30,
    path="send",
    token=token,
    reason="service restored",
)
assert not q.blocked()
```

## Confirm recovery

A handler exception propagates after failure settlement. A successful call returns true.

```python
def reserve(run, token):
    sent.add((run, token))


assert q.work("north-1", {"reserve": reserve}, clock=lambda: 31)
assert db.replay("pump").status == "completed"
assert len(sent) == 2
db.close()
```

## Shutdown and restore

Use `flowroom.dispatch.pool` with a connection factory, a threading.Event as stop, on_error and an explicit worker count. Set stop before shutdown. Join the pool after active handlers return. Use distinct worker prefixes per process. Run sweep separately for timers. Use the async worker or a separate renewal loop for long work.

Pause writers before a restore. Keep destination deduplication records outside the restored database. Restore the complete database, reopen with the same pinned definitions and verify histories. Compare unsettled tokens against the external ledger. Reclaim expired leases only after reconciliation. Test the procedure with `python -S -m unittest tests.test_forty.Cases.test_restore`. This lab covers a local snapshot and a simulated destination.

The isolated PostgreSQL lab also dumps the schema while two leases are active. It records simulated external receipts, restores the dump in a second database, reconciles both deliveries and replays every restored run. Reconcile is a read-only inspection. Revalidate the delivery token before any live settlement. A receipt lookup must be authoritative for the destination.

A replay without a checkpoint must begin with a start event. If the first record contains a transition such as a tick instead, replay raises Conflict for the missing initial snapshot. Stop delivery for that case and compare the log against a trusted backup. Do not invent a start event or change historical command keys.
