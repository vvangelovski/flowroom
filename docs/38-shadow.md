# Rehearse a policy change

Rename a procurement step while orders are still open. Rehearsal checks today's state. Shadow replay asks whether the new graph would have accepted the same commands in the past.

## Build two versions

The role and destination stay unchanged.

```python
from flowroom import Flow, Store, end, task, first


def order(version, step):
    return Flow("order", version, step, **{step: task(first("finance"), "done"), "done": end()})


old, new = order(1, "check"), order(2, "review")
plan = old.upgrade_to(new)
assert plan.suggestions() == {"check": "review"}
```

## Prepare different histories

Use one completed case and one open order.

```python
db = Store()
db.start("open", old)
db.start("closed", old)
db.send("closed", "vote", actor="Jo", path="check", seat="finance", expected=1, key="v", now=1)
assert db.get("closed").status == "completed"
```

## Find the broken command

Without a mapping, the original path disappears at revision two.

```python
problem = plan.shadow(db, "closed")
assert problem["revision"] == 2 and "conflict" in problem
```

## Review the suggestion

Suggestions require a unique matching node at the same nesting level. Confirm the business meaning yourself.

```python
mapped = plan.rename("check", "review")
assert mapped.shadow(db, "closed")["status"] == "completed"
```

## Look for changed waits

The comparison considers normalized pending paths, status and earliest due time.

```python
assert plan.shadow(db, "open")["changes"] == [1]
assert mapped.shadow(db, "open")["changes"] == []
```

## Page over open orders

Use the dry run to estimate scope before creating a job.

```python
records = list(mapped.rehearse(db, now=2, limit=10))
assert any(run == "open" and "conflict" not in result for run, result in records)
```

## Confirm isolation

No new event should appear in either history.

```python
assert db.replay("open").revision == 1
assert db.replay("closed").revision == 2
db.close()
```

Rehearsal is a live scan. New cases can arrive between pages. Shadow replay executes graph transitions in memory and stops at an incompatible command or earlier upgrade boundary. It does not call an external supplier. Compare business facts separately if a policy can change prices or amounts.
