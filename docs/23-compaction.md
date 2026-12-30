# Reduce history size without dropping receipts

Large repeated case facts can dominate historical payloads. Compaction rewrites old event bodies while keeping every command, revision and receipt. Take and verify a backup first.

## Build a long history

This case reports repeated inspection readings against an unchanged equipment record.

```python
from flowroom import Flow, Store, events, end
from flowroom.storage import expand_history

db = Store()
inspection = Flow("press", 1, "watch", watch=events(reading="watch", finish="done"), done=end())
db.start("P7", inspection, manual="inspection " * 500)
for i in range(1, 26):
    db.send(
        "P7",
        "signal",
        path="watch",
        event="reading",
        value=i,
        key=str(i),
        expected=i,
        now=i,
        token=i,
    )
assert db.inspect("P7").events == 26
```

## Page through the audit trail

The cursor is an exclusive revision. A stream fixes its upper bound at first iteration.

```python
tail = list(db.stream("P7", after=22, page_size=2))
assert [s.revision for key, cmd, s in tail] == [23, 24, 25, 26]
```

## Estimate savings

Dry-run replay validates the history. The byte estimate covers serialized command and result text. Database pages, indexes and WAL are outside the estimate.

```python
plan = db.compaction_plan("P7", checkpoint_every=5, retain_latest=2)
assert plan.estimated_savings > 0
assert db.inspect("P7").history_bytes == plan.before
```

## Execute and verify

The plan rechecks revision and size under a transaction. Re-plan after intervening activity. Allow time for a full replay while holding the case lock.

```python
receipt = db.get("P7")
stats = plan.execute(db)
assert stats.history_bytes == plan.after
assert db.replay("P7") == receipt
assert db.case("P7").at(revision=5).data["facts"]["reading"] == 4
```

## Undo the encoding

Before re-planning a delta history or moving to an older reader, expand it while the new code is still installed.

```python
expanded = expand_history(db, "P7")
assert expanded.history_bytes == plan.before
assert expanded.checkpoints == expanded.events
db.close()
```

All readers must support the encoding before compaction. A checkpoint may itself be compressed. Small bodies may stay plain when the delta costs more. This operation cannot enforce a deletion or privacy policy.
