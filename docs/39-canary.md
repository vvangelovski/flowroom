# Upgrade a small group first

Move three repairs to a new version. Stop after one and resume from a new connection. In production, run a representative rehearsal first.

## Create durable storage

A temporary directory keeps this drill disposable.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from flowroom import Flow, Store
from flowroom.samples import example

root = TemporaryDirectory()
path = Path(root.name) / "repair.db"
old = example()
plan = old.upgrade_to(Flow.load(old.document | {"version": 2}))
db = Store(path)
for key in ["A", "B", "C"]:
    db.start(key, old, high=False)
assert db.get("A").revision == 1
```

## Freeze the scope

The job captures running cases on the source version and their revisions.

```python
settings = dict(job="november", reason="approved v2", canary=1)
job = plan.rollout(db, **settings)
assert job.status().total == 3
```

## Run the canary

Case IDs determine order. Select a representative pilot dataset if alphabetical order is biased.

```python
report = job.step(now=1)
assert (report.phase, report.applied) == ("review", 1)
assert db.get("A").data["version"] == 2
```

## Check the gate

Polling cannot promote a migration.

```python
assert job.step(now=2) == report
assert db.get("B").data["version"] == 1
db.close()
```

## Reopen

Recover the same job with identical parameters.

```python
db = Store(path)
job = plan.rollout(db, **settings)
assert job.status() == report
```

## Approve and advance

Authorize the operator in the application before calling promote.

```python
assert job.promote().phase == "running"
assert job.step(now=3, limit=1).applied == 2
```

## Check all receipts

A repeated step after completion is harmless.

```python
assert job.step(now=4).phase == "done"
assert job.step(now=4).applied == 3
assert all(db.replay(k).revision == 2 for k in "ABC")
db.close()
root.cleanup()
```

A job which fits entirely within the canary finishes directly. Work submitted after preparation needs a new job. Use the same job name only to resume the same plan. A new version is needed to reverse an already committed migration.
