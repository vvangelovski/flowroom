# Upgrade in-flight cases

Move a two-person approval while keeping the finance vote and the original deadline. Work from an immutable list of run IDs and revisions. The same list serves as the resume token after a partial deployment.

## Describe the change

Version numbers grow monotonically. A rename is explicit even if the seats are unchanged.

```python
from flowroom import Flow, Store, Conflict, task, quorum, end


def version(number, path):
    return Flow(
        "purchase",
        number,
        path,
        **{
            path: task(quorum(2, "finance", "audit"), "done", timeout=90, expired="done"),
            "done": end(),
        },
    )


v1, v2 = version(1, "review"), version(2, "panel")
assert v1.name == v2.name
```

## Create a pending vote

The old deadline remains 90. A production timeout should route to an escalation or a failure state.

```python
db = Store()
db.start("P1", v1)
state = db.send(
    "P1", "vote", seat="finance", path="review", actor="A", key="vote", expected=1, now=1
)
assert state.due == 90
```

## Reject ambiguous changes

The engine will not silently discard an approval.

```python
plan = v1.upgrade_to(v2).rename("review", "panel")
try:
    plan.preview(state, now=3)
except Conflict as e:
    assert "vote" in str(e)
else:
    raise AssertionError("Expected a conflict")
```

## Specify vote disposition

Use reset_votes for seats that must be collected again. Recheck preserved signers against current access policy before committing.

```python
keep = plan.preserve_votes("finance")
impact = keep.preview(state, now=3)
assert impact["active"]["after"]["panel"]["votes"] == {"finance": "A"}
reset = plan.reset_votes("finance")
assert not reset.convert(state, 3).data["active"]["panel"]["votes"]
```

## Choose deadline semantics

Keeping a timer preserves the absolute deadline. Restart uses the new duration from migration time. Resolve already expired work first.

```python
assert keep.convert(state, 3).due == 90
assert keep.deadlines("restart").convert(state, 3).due == 93
```

## Dry-run a portfolio

A conflict is returned per row. Consume the generator completely and check each result.

```python
manifest = [("P1", 2), ("gone", 1)]
options = dict(job="may", reason="rename", now=3)
assert db.preview(keep, now=3)[0][0] == "P1"
dry = dict(keep.batch(db, manifest, **options))
assert "conflict" in dry["gone"]
assert db.get("P1") == state
```

## Resume an interrupted batch

Each case commits independently. Preserve job, reason, timestamp, plan and revision across retries.

```python
good = manifest[:1]


def execute():
    return list(keep.batch(db, good, **options, dry_run=False))


assert execute() == execute()
assert db.replay("P1").pending == ("panel",)
```

## Restore earlier logic

Reverse builds a newer definition and a reverse mapping for compatible changes. Existing external effects stay in place.

```python
back = keep.reverse(version=3)
back.apply(db, "P1", expected=3, key="back", now=4, reason="rollback")
assert db.replay("P1").pending == ("review",)
db.close()
```

## Safety boundary

Active tasks, delays and waits can move within their existing branch. Active groups must retain their branch names, selectors and thresholds. Mappings that would auto-approve, remove an owner, change a waiting event or abandon a pending effect fail. The reverse helper rejects destructive policies. A dry run cannot lock a future decision. A stale row requires a fresh review.

In Django, pass action `upgrade` to `flowroom.django.send` with target, policy from `plan.policy()` and reason. The application must authorize the upgrade and pin the expected source definition under the row lock.
