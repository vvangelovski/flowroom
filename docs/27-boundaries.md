# Escalate work and handle errors

Choose a reminder when the original reviewer still owns the decision. Choose an interrupting deadline when ownership transfers.

## Leave the original review open

An isolated top-level reminder creates one additional human task. Both must finish once the reminder has fired.

```python
from flowroom import Flow, Scenario, task, first, effect, instances, end

service = Flow(
    "repair",
    1,
    "inspect",
    inspect=task(first("tech"), "done", timeout=10, expired="check") | {"remind": True},
    check=task(first("lead"), "done"),
    done=end(),
)
run = Scenario(service).given().advance(seconds=10)
run.expect("inspect", "check").approve("lead", by="Leo").expect("inspect")
```

## Finish the original work

A second clock advance creates no duplicate reminder. Early completion suppresses the alert entirely.

```python
run.advance(days=1).approve("tech", by="Ada").assert_completed()
early = Scenario(service).given().approve("tech", by="Ada")
assert early.advance(seconds=12).state.revision == 2
```

## Catch a business error

An effect can expose catch-all error and escalation boundaries. A worker still needs the live lease. Use a normal failure for a transient delivery error.

```python
payment = Flow(
    "payment",
    1,
    "pay",
    pay=effect("transfer", "done") | {"error": "manual", "escalation": "manual"},
    manual=task(first("finance"), "done"),
    done=end(),
)
case = Scenario(payment).given().send("claim", path="pay", token=1, seconds=20)
case.send("throw", path="pay", route="error", token=1, lease=case.state.revision)
case.expect("manual").approve("finance", by="Iva").assert_completed()
```

## End a parallel review early

The threshold counts completed child instances. Identity checks apply within each child. Use a single quorum task when distinct people must sign.

```python
board = Flow(
    "board", 1, "panel", panel=instances(first("lead"), 3, "done", complete=2), done=end()
)
case = Scenario(board).given()
for i, actor in enumerate(("Ana", "Bo")):
    case.approve("lead", by=actor, path=f"panel/item{i}/review")
case.assert_completed()
assert Flow.from_bpmn(board.to_bpmn()).document == board.document
```

## Run sequential reviews

Sequential fixed cardinality becomes a child chain. The importer accepts a literal completed-count threshold. Any unneeded later steps disappear in normalization.

```python
seq = Flow(
    "serial", 1, "panel", panel=instances(first("lead"), 2, "done", sequential=True), done=end()
)
review = Scenario(seq).given().expect("panel/series/item0")
review.approve("lead", by="Ana").expect("panel/series/item1")
review.approve("lead", by="Bo").assert_completed()
```

A thrown error retires the failed action without registering its undo handler. Reconcile any uncertain external side effect before choosing that route. Reminders are single-shot and cannot loop back into their source.
