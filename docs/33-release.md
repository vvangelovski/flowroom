# Rehearse a policy change

Use this checklist when replacing a workflow version. Start with a representative in-flight case and keep the old definition available until the last case has migrated.

## Capture the existing approval

An urgent maintenance order already has a safety signature.

```python
from flowroom import Store, Flow
from flowroom.samples import example

db = Store()
old = example()
db.start("P7", old, high=True)
checkpoint = db.send(
    "P7", "vote", key="first", expected=1, path="panel", seat="safety", actor="Ana", now=2
)
assert checkpoint.pending == ("panel",)
```

## Test a stricter requirement

V2 requires all three signers. The existing safety vote remains valid under an explicit migration rule.

```python
doc = old.document
doc["version"] = 2
doc["nodes"]["panel"]["need"] = 3
new = Flow.load(doc)
plan = old.upgrade_to(new).preserve_votes("safety")
trial = plan.convert(checkpoint, 3)
assert trial.data["active"]["panel"]["need"] == 3
assert trial.due == checkpoint.due
assert db.get("P7") == checkpoint
```

## Check the old policy in isolation

Forking history keeps real assignments unchanged. The original rule would advance with a second signature.

```python
fork = db.case("P7").fork(2)
old_result = fork.send("vote", now=3, path="panel", actor="Bo", seat="quality")
assert old_result.state.pending == ("sign",)
assert db.get("P7").revision == 2
```

## Commit a revision-fenced upgrade

If the revision changes between preview and commit, re-evaluate the case before proceeding.

```python
updated = plan.apply(db, "P7", now=3, key="migration", expected=2, reason="policy change")
assert updated == trial
assert db.case("P7").verify(checkpoint) == updated
```

## Verify the changed behavior

Require the remaining audit signature before advancing. Replay confirms recorded commands and version selection.

```python
second = db.send(
    "P7", "vote", key="second", expected=3, now=4, path="panel", seat="quality", actor="Bo"
)
assert second.pending == ("panel",)
assert db.replay("P7") == second
db.close()
```

## Release checklist

1. Verify the source checkout with `python -S verify.py` and the configured Django environment with `python verify.py --full`.
2. Test a restore in isolation and verify provider receipts.
3. Exercise upgrades against actual case shapes. Resolve pending timers and incompatible assignments.
4. Check worker capabilities, start with a small cohort and monitor rejected commands, overdue work and retry backlog.
5. Pause expansion on unexpected drift. Preserve receipts and restore earlier logic under a newer version only after testing the reverse mapping.

## Preview many distinct inputs

The optional approval planner accepts a factory that binds a pure policy evaluator to a domain and version. Use this for large batches where facts rarely repeat. The bound evaluator must validate each input, produce a new receipt and agree with the source registry. This API serves the earlier approval-record schema. Use `Store.preview` for graph snapshots.

```python
from flowroom import BoundPreview
from types import SimpleNamespace


def bind(domain, version):
    threshold = {1: 500000, 2: 200000}[version]

    def decide(facts):
        if type(facts["cents"]) is not int:
            raise TypeError("Expected integer cents")
        route = "finance" if facts["cents"] >= threshold else "buyer"
        return {"facts": facts.copy(), "route": route}

    return decide


registry = SimpleNamespace(
    definition=lambda domain, v: {"version": v}, roles=lambda definition, route: [route]
)
preview = BoundPreview(registry, bind)
order = SimpleNamespace(
    domain="orders",
    state="pending",
    pk=42,
    revision=3,
    definition={"version": 1},
    policy=1,
    votes={},
    decision=bind("orders", 1)({"cents": 320000}),
)
change = preview.preview(order, workflow=2, policy=2)
assert change["old"] == ["buyer"] and change["new"] == ["finance"]
preview.clear()
```

Keep a binding for one read-consistent batch. Discard it when the registry changes. In the comparison folder run `python bind_check.py` to compare 40,000 complete receipts and check mutation isolation.

## Handle both repeated and distinct inputs

For existing approval records, pass a pure binding factory to PreviewBatch. It returns one evaluator per domain and policy version. Each evaluator must return a fresh receipt with exactly the same content as the original decision method. After a sample shows too few cache hits, PreviewBatch stops serializing and retaining inputs and continues through the bound evaluator. Use a fresh batch for each read transaction. Keep the application policy immutable over that transaction.

```python
from types import SimpleNamespace
from flowroom.planner import PreviewBatch


def bind(domain, version):
    threshold = 100 * version

    def decide(facts):
        return {
            "facts": dict(facts),
            "route": "review" if facts["cost"] >= threshold else "routine",
        }

    return decide


app = SimpleNamespace(
    roles=lambda d, r: [r],
    definition=lambda domain, v: {"version": v},
    decide=lambda domain, v, facts: bind(domain, v)(facts),
)
batch = PreviewBatch(app, bind=bind)
for cost in range(120):
    assert batch.decide("order", 1, {"cost": cost}) == app.decide("order", 1, {"cost": cost})
assert not batch.enabled
```
