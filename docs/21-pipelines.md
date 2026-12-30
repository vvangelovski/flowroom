# Commit related commands together

Use a pipeline when a business operation must create several cases or issue several commands together. The examples in each chapter run in order in a fresh interpreter. Switch the store to PostgresStore to use the same interface on a private PostgreSQL schema.

## Start and sign in one transaction

A pipeline queues work until flush or successful context exit. The host has already authenticated Ada.

```python
from flowroom import Conflict, Flow, Store, task, first, end

db = Store()
permit = Flow("permit", 1, "check", check=task(first("lead"), "done"), done=end())
vote = dict(path="check", seat="lead", actor="Ada", now=2, key="vote", expected=1)
with db.pipeline() as batch:
    batch.start("A", permit)
    batch.send("A", "vote", **vote)
assert [s.status for s in batch.results] == ["running", "completed"]
```

## Repeat after losing the response

Keep the exact command, time and key. A new time changes the request.

```python
with db.pipeline() as repeated:
    repeated.start("A", permit)
    repeated.send("A", "vote", **vote)
assert repeated.results == batch.results
assert len(db.history("A")) == 2
```

## Roll back on stale input

A stale revision invalidates this flush. Immutable definition registration can survive rollback.

```python
try:
    with db.pipeline() as failed:
        failed.start("B", permit)
        failed.send("B", "vote", **(vote | {"expected": 7}))
except Conflict:
    assert db.metrics(2)["runs"] == 1
else:
    raise AssertionError("Accepted stale vote")
```

## Keep valid items

Choose independent receipts when unrelated cases can succeed separately. Inspect every exception before advancing an import cursor.

```python
with db.pipeline(atomic=False) as independent:
    independent.start("A", permit, changed=True)
    independent.start("B", permit)
assert isinstance(independent.results[0], Conflict)
assert independent.results[1] == db.get("B")
```

## Place an explicit commit boundary

Every flush is separate. Context exit cannot undo a prior successful flush. Infrastructure errors propagate.

```python
with db.pipeline(limit=1) as batch:
    batch.start("C", permit)
    assert batch.flush()[0].revision == 1
    batch.send("C", "vote", **vote)
assert db.replay("C").revision == 2
db.close()
```

PostgreSQL can combine distinct starts of the same definition using arrays. Mixed commands lock cases in a stable order. Untimed human transitions can use a revision-checked statement. Timer, delivery and complex paths retain the transactional fallback. Deploy the schema before opening worker connections.
