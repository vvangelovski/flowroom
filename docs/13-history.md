# Investigate a disputed approval

A pump repair was approved by a safety reviewer. Which choices were available before that vote? This chapter reads a recorded case and tries a different decision in memory. Run the examples in order within this chapter.

## Record the original request

Use stable identifiers from the application. All clocks below are integer seconds.

```python
from flowroom import Store, Conflict
from flowroom.samples import example

db = Store()
initial = db.start("pump", example(), high=True)
assert initial.revision == 1
```

## Keep the original command

Repeat the same key and payload after an uncertain response.

```python
vote = dict(
    action="vote", key="review-01", expected=1, now=30, actor="Ada", path="panel", seat="safety"
)
accepted = db.send("pump", **vote)
assert db.send("pump", **vote) == accepted
```

## Inspect a revision

Reading an earlier state leaves the current case untouched.

```python
case = db.case("pump")
before = case.at(revision=1)
assert before == initial and db.get("pump").revision == 2
```

## Compare two snapshots

The diff contains changed top-level fields. Protect it as business data.

```python
changes = before.diff(accepted)
assert changes["active"]["after"]["panel"]["votes"] == {"safety": "Ada"}
```

## Try an alternative

Sandbox.send returns a fresh branch. A fork has no database writer or handler registry.

```python
alternative = case.fork(1).send("vote", now=30, actor="Lin", path="panel", seat="audit")
assert alternative.state != accepted
assert db.get("pump") == accepted
```

## Page through commands

Keep the last returned revision as the exclusive cursor. Each item includes the raw request.

```python
page = case.timeline(limit=1)
assert page[0][0] == 1
assert case.timeline(after=page[-1][0])[0][1]["action"] == "vote"
```

## Verify the suffix

Only use a previously verified snapshot. Suffix replay trusts the earlier prefix. Full replay checks the complete history.

```python
assert case.verify(before) == db.replay("pump")
try:
    case.verify(alternative.state)
except Conflict:
    pass
else:
    raise AssertionError("Unrecorded checkpoint accepted")
```

## Commit related changes together

A stale command cancels the entire batch for one run. Use the access layer for untrusted requests.

```python
finish = vote | dict(actor="Bo", seat="quality", expected=2, key="review-02")
try:
    db.batch("pump", [finish, finish | {"key": "bad"}])
except Conflict:
    assert db.get("pump") == accepted
assert db.batch("pump", [finish])[0].pending == ("sign",)
db.close()
```

## Incident checklist

Capture a protected backup before investigation. Compare full replay to the current snapshot. If they disagree, stop further commands and investigate the first divergent revision. Record a new authorized correction instead of editing event rows. A fork cannot undo an external reservation.
