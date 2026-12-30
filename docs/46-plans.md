# Compile repeated approval paths

Compile once for a stable version. A compiled plan owns a separate graph and resolves seats and quorum thresholds during creation. The caller still authenticates each vote.

## Define a purchase gate

```python
from flowroom import Flow, task, quorum, end

purchase = Flow(
    "buy", 1, "check", check=task(quorum(2, "buyer", "finance", "director"), "done"), done=end()
)
```

## Pin the graph

```python
plan = purchase.compile()
assert plan.flow.document == purchase.document
```

## Start a case

```python
case = plan.start(order=42)
assert case.pending == ("check",)
```

## Check the first seat

```python
assert plan.after_votes("check", {"buyer"}) == "check"
```

## Check two seats

```python
assert plan.after_votes("check", {"finance", "buyer"}) == "done"
```

## Reject an unknown role

```python
from flowroom import Conflict

try:
    plan.after_votes("check", {"supplier"})
except Conflict as error:
    assert "seats" in str(error)
else:
    raise AssertionError
```

## Use the engine to retain identity

```python
one = plan.apply(case, "vote", path="check", seat="buyer", actor="A", now=1)
assert one.status == "running"
```

## Finish the order

```python
two = plan.apply(one, "vote", path="check", seat="finance", actor="B", now=2)
assert two.status == "completed"
```

## Compare results with the ordinary graph

```python
assert purchase.apply(one, "vote", path="check", seat="finance", actor="B", now=2) == two
```

## Confirm the first snapshot is unchanged

```python
assert case.revision == 1 and two.revision == 3
```

Use after_votes only when your host persists and validates every signoff. Use apply when the engine owns the votes, timers and transition checks.
