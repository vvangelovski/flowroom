# Plan a version cutover

Treat a rejected historical command as a migration design problem. The following version needs a newly introduced fact after approval.

## Build the original graph

```python
from flowroom import Flow, Store, task, first, end, choose

gate = task(first("buyer"), "finish")
a = Flow("order", 1, "q", q=gate, finish=end())
```

## Add a conditional route

```python
b = Flow(
    "order",
    2,
    "q",
    q=task(first("buyer"), "route"),
    route=choose("high", "extra", "finish"),
    extra=task(first("director"), "finish"),
    finish=end(),
)
```

## Create two histories

```python
db = Store()
db.start("legacy", a)
db.start("ready", a, high=False)
```

## Submit equivalent votes

```python
for run in ("legacy", "ready"):
    db.send(run, "vote", seat="buyer", path="q", actor="Jo", expected=1, now=1, key="v")
```

## Identify the affected population

```python
delta = a.compare(b).replay(db, ["legacy", "ready"])
assert len(delta.changes) == 1
```

## Inspect the rejected command

```python
change = delta.changes[0]
assert change.run == "legacy" and change.revision == 2
assert "high" in change.reason
```

## Require review

```python
try:
    delta.assert_no_approval_regressions()
except AssertionError:
    pass
else:
    raise AssertionError
```

## Keep the supported population separate

```python
a.compare(b).replay(db, ["ready"]).assert_no_approval_regressions()
```

## Verify approvals on the new graph

```python
b.verify().requires("q").explore().assert_valid()
```

## Close the read session

```python
assert db.replay("legacy").status == "completed"
db.close()
```

Plan an explicit source of historical facts. Avoid silently assigning a default that weakens approvals. The comparison evaluates recorded input only and cannot authorize a production rollout.
