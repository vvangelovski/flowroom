# Test rejected operations

A useful test asserts the reason for a denial and verifies that authority and state remain intact. This small harness stays independent of Django.

## Define a negative assertion

```python
def rejects(error, operation):
    try:
        operation()
    except error as exc:
        return str(exc)
    raise AssertionError("Unexpected success")
```

## Build a repair

```python
from flowroom import Store, Conflict
from flowroom.samples import example

db = Store()
model = example()
state = db.start("pump", model, high=True)
```

## Inspect an incorrect seat

```python
case = db.case("pump")
assert case.why_not("vote", path="panel", actor="Jo", seat="buyer")
```

## Submit a valid command

```python
vote = {"path": "panel", "actor": "Jo", "seat": "safety", "key": "v1", "expected": 1, "now": 1}
receipt = db.send("pump", "vote", **vote)
```

## Change the actor on a used key

```python
assert (
    "key"
    in rejects(Conflict, lambda: db.send("pump", "vote", **(vote | {"actor": "Sam"}))).lower()
)
```

## Check for stale state

```python
assert (
    "stale"
    in rejects(Conflict, lambda: db.send("pump", "vote", **(vote | {"key": "v2"}))).lower()
)
```

## Prevent duplicate voters

```python
assert case.why_not("vote", path="panel", actor="Jo", seat="quality")
```

## Reject an impossible clock

```python
assert "clock" in case.why_not("vote", path="panel", actor="Sam", seat="quality", now=0).lower()
```

## Replay the original key

```python
assert db.send("pump", "vote", **vote) == receipt
```

## Verify the history length

```python
assert len(case.timeline()) == 2 and db.replay("pump") == receipt
db.close()
```

Use the exception class for control flow. Human-readable text may change. The analyzer's FR codes identify findings. Never expose raw facts or exception details in a public endpoint.
