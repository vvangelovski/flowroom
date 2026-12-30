# Connect an external worker

Deliver effects outside the database transaction. A successful queue submission and a finished external action are different milestones. Decide which one your workflow waits for.

## Give mail its own lane

The mail bridge acknowledges the enqueue operation. Use a follow-up wait when the workflow needs confirmed delivery.

```python
from flowroom import Flow, Store, Dispatch, Rooms, effect, end

db = Store()
rooms = Rooms(db)
mail = Flow("letter", 1, "out", out=effect("mail", "done"), done=end())
Dispatch(db, "mail").publish("letter-1", mail)
assert db.claim(1) is None
```

## Provide an idempotent enqueue function

A durable provider should persist the idempotency key with its accepted request. A set is enough for this simulation.

```python
accepted = set()


def enqueue(*, run, idempotency_key):
    accepted.add(idempotency_key)


assert rooms.mailroom(enqueue, clock=lambda: 1)
assert accepted == {("letter-1", 1)}
assert db.replay("letter-1").status == "completed"
```

## Delegate a long-running job

The engine bridge submits the lease to the host. Keep the lease private and renew it while working.

```python
job_flow = Flow("job", 1, "work", work=effect("generate", "done"), done=end())
Dispatch(db, "batch").publish("report", job_flow)
sent = []
job = rooms.engineroom("batch", sent.append, now=5, lease=10)
assert job == sent[0]
assert db.get("report").status == "running"
```

## Recover an expired lease

A replacement claim gets a fresh lease and the same business token. Check the external provider before reissuing the action.

```python
again = rooms.engineroom("batch", sent.append, now=15, lease=10)
assert again["token"] == job["token"]
assert again["lease"] != job["lease"]
```

## Reconcile a duplicate response

Settle with the winning lease. A repeated success returns the same receipt even after the original deadline.

```python
done = db.settle(again, now=16, success=True)
assert done.status == "completed"
assert db.settle(again, now=50, success=True) == done
assert db.metrics(50)["active_leases"] == 0
db.close()
```

A crash between the external write and local acknowledgement can repeat delivery. A provider that cannot deduplicate needs an explicit reconciliation step. No worker protocol can infer the state of an unreachable external system.
