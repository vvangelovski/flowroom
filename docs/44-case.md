# Answer questions about a live case

An operator wants to know why a purchase is waiting and what would happen if finance approved. Inspect a historical revision without writing a vote.

## Open a case

The handle contains a store and a run ID. Each unpinned call observes the latest revision.

```python
from flowroom import Store
from flowroom.samples import example

db = Store()
db.start("PO", example("procurement"), high=False)
case = db.case("PO")
assert "routine" in case.explain()
```

## Pin a revision

Use a fixed revision when explaining several facts from one snapshot.

```python
branch = case.fork(1)
assert branch.state.pending == ("routine",)
```

## Ask why an action would fail

The answer describes transition validation. Check authorization separately.

```python
reason = case.why_not("vote", revision=1, path="routine", seat="buyer", actor="Ada")
assert isinstance(reason, str) and reason
```

## Validate the correct seat

A valid graph command returns None.

```python
assert case.why_not("vote", path="routine", seat="finance", actor="Ada") is None
```

## Simulate an approval

A sandbox contains a definition and a snapshot. It has no live connection.

```python
after = branch.simulate(approver="Ada", path="routine", seat="finance", now=1)
assert after.state.pending == ("sign",)
```

## Compare both states

The state diff is useful for local support. Redact facts before sharing it.

```python
changes = branch.state.diff(after.state)
assert changes["revision"] == {"before": 1, "after": 2}
assert "active" in changes
```

## Verify isolation

No callback, lease or receipt has been created by the simulation.

```python
assert len(case.timeline()) == 1
assert db.replay("PO") == branch.state
db.close()
```

For an actual approval, fetch the latest state, authenticate the actor and submit a command through your authorized service with an expected revision and idempotency key. A successful simulation never reserves a seat.
