# Recover an interrupted rollout

Workers can complete a case between rehearsal and rollout. Preserve their work. A stale revision pauses the job. A raised exception rolls back the current page.

## Start a two-case job

Use a small group to exercise a whole page.

```python
from flowroom import Flow, Store, first, task, end

old = Flow("repair", 1, "check", check=task(first("safety"), "done"), done=end())
plan = old.upgrade_to(Flow.load(old.document | {"version": 2}))
db = Store()
for key in "AB":
    db.start(key, old)
job = plan.rollout(db, job="fix", reason="trial", canary=2)
assert job.status().phase == "canary"
```

## Interrupt the second conversion

Keep acceptance checks pure. Any exception must leave both cases on the source.

```python
def interrupt(run, before, after):
    if run == "B":
        raise RuntimeError("interrupted")
    return True


try:
    job.step(now=1, accept=interrupt)
except RuntimeError:
    assert job.status().applied == 0
assert db.get("A").revision == 1
```

## Pause intentionally

Returning false commits earlier successes in the page and records the checkpoint.

```python
status = job.step(now=2, accept=lambda *args: False)
assert status.problem == "A" and status.phase == "paused"
```

## Resume after inspection

Read the current revision and revalidate the conversion.

```python
revision = db.replay("A").revision
assert job.resume(run="A", expected=revision, now=3).phase == "canary"
```

## Simulate concurrent work

The safety desk completes B while the operator is reviewing A.

```python
db.send("B", "vote", seat="safety", actor="Jo", path="check", now=3, expected=1, key="v")
report = job.step(now=4)
assert report.problem == "B" and report.applied == 1
```

## Record an exception

A closed case can be left on its historical definition. Capture the reason and require its current revision.

```python
report = job.exclude(run="B", expected=2, reason="closed on v1")
assert report.phase == "done" and report.total == 1
assert job.exclusions() == [("B", 2, "closed on v1")]
```

## Reconcile the original count

Track the difference between migrated and excluded orders.

```python
assert report.applied + len(job.exclusions()) == 2
assert db.replay("B").data["version"] == 1
db.close()
```

An exclusion changes the job's remaining scope. The case and its receipts stay untouched. Keep the operator identity and approval evidence with your change record. Never auto-exclude every conflict.
