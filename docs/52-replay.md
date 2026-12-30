# Compare releases against history

Check a proposed definition against completed and live orders. The comparison reports the first changed work signature or rejected command per case. It calls no external handlers.

## Construct versions

```python
from flowroom import Flow, Store, task, first, end


def approval(v, role):
    return Flow("order", v, "q", q=task(first(role), "done"), done=end())


old = approval(1, "finance")
new = approval(2, "finance")
```

## Create a representative sample

```python
db = Store()
for key in ("open", "closed"):
    db.start(key, old)
```

## Complete one order

```python
db.send("closed", "vote", seat="finance", actor="Ada", path="q", expected=1, key="v", now=1)
assert db.get("closed").status == "completed"
```

## Inspect static differences

```python
comparison = old.compare(new)
assert comparison.changed() == ()
```

## Check the sampled histories

```python
runs = ["open", "closed"]
result = comparison.replay(db, runs)
assert result.checked == 2
```

## Fail the build on any work change

```python
result.assert_no_approval_regressions()
```

## Replace the finance seat

```python
changed = old.compare(approval(3, "director"))
assert changed.changed() == ("q",)
```

## Read per-case impacts

```python
deltas = changed.replay(db, runs)
assert [x.run for x in deltas.changes] == runs
```

## Check the first divergent revision

```python
assert deltas.changes[0].revision == 1
assert deltas.changes[0].before != deltas.changes[0].after
```

## Check live data stayed untouched

```python
assert db.replay("open").revision == 1
assert db.replay("closed").revision == 2
db.close()
```

The work signature covers status, paths, kinds, seats, quorum, due times, effect names and recorded voters. Compare prices, external messages and policy metadata separately. Keep histories on one definition. Use Upgrade.shadow for explicit path mappings.
