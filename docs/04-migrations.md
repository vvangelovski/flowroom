# Move a pending review safely

Make a new definition for each policy change. Keep the old one available for history. Flowroom validates the definition identity on pure transitions. Store pins one document per name and version.

## Preview a stricter review

```python
from flowroom import Flow, Store, Conflict, task, end, everyone
from flowroom.samples import example

v1 = example()
v2 = Flow(
    "maintenance",
    2,
    "clearance",
    clearance=task(everyone("safety", "manager"), "done"),
    done=end(),
)
s = v1.start(high=True)
s = v1.apply(s, "vote", path="panel", seat="safety", actor="Sam", now=1)
plan = v1.preview(s, v2, "clearance")
assert plan["reset"] == {"safety": "Sam"}
assert plan["after"] == ["safety", "manager"]
assert s.data["version"] == 1
```

The operator must explicitly map a current task to a destination task. The engine cannot decide whether bypassing earlier nodes in the destination is acceptable. Check business prerequisites, prior signatures and notification requirements before issuing the command.

## Commit against the reviewed revision

```python
with Store() as db:
    db.start("press", v1, high=True)
    current = db.send(
        "press", "vote", key="one", expected=1, now=1, path="panel", seat="safety", actor="Sam"
    )
    assert current == s
    db.register(v2)
    result = db.send(
        "press",
        "migrate",
        key="change-17",
        expected=plan["revision"],
        path="clearance",
        version=2,
        reason="Require manager",
        now=2,
    )
    assert result.data["active"]["clearance"]["votes"] == {}
    assert db.replay("press") == result
    assert db.history("press")[1][2] == current
```

A migration resets existing votes, issues a new activation token and starts any destination timeout at migration time. It preserves the original facts. The full history retains earlier votes. A stale revision fails. Reload and preview again before applying the change.

## Reject an unsafe checkpoint

```python
from flowroom import parallel

pair = Flow("maintenance", 1, "both", both=parallel(a=v1, b=v1, then="done"), done=end())
try:
    pair.preview(pair.start(high=False), v2, "clearance")
except Conflict:
    pass
else:
    raise AssertionError("Migration across active branches was accepted")
```

A safe checkpoint has exactly one active top-level human task, no parallel group and no pending compensation obligations. Versions increase monotonically. To reverse a policy change, issue a higher version with restored rules. Historical rewind is outside this API.

## Earlier approval API

The legacy Workflow classes and Runtime commands continue to use Review, Actor and Change. Their migration contract includes a registered decision policy and domain-specific hooks. PreviewBatch accelerates repeated legacy previews by caching JSON-compatible results within one read batch. Use only pure registries fixed for the batch. Low reuse disables the cache. The graph API uses Instance, Entry and Assignment in Django and a separate schema in Store. No automatic conversion between these persistence formats is attempted.
