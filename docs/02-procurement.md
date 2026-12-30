# Durable procurement

A buyer needs evidence that two independent reviewers approved a high-risk order. Persist the first vote, close the program, then reopen the case. Use this example in one interpreter. Each chapter starts in a fresh interpreter.

## Start and inspect the inbox

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from flowroom import Store, Conflict
from flowroom.samples import example

folder = TemporaryDirectory()
file = Path(folder.name) / "orders.db"
orders = example("procurement")
with Store(file) as db:
    start = db.start("PO-42", orders, now=100, high=True)
    assert start.due == 86500
    assert db.inbox("finance") == [("PO-42", "panel", 86500)]
    vote = dict(expected=1, now=110, key="screen-18", path="panel", seat="finance", actor="Eva")
    first_vote = db.send("PO-42", "vote", **vote)
    assert first_vote.revision == 2
```

Use integer UTC seconds. The example uses synthetic timestamps. Pass a stable key per logical command. A request retry must retain every original argument, including expected revision and time.

## Retry safely after reopening

```python
with Store(file) as db:
    assert db.send("PO-42", "vote", **vote) == first_vote
    assert db.inbox("finance") == []
    try:
        db.send("PO-42", "vote", **(vote | {"actor": "someone_else"}))
    except Conflict:
        assert len(db.history("PO-42")) == 2
    else:
        raise AssertionError("A key was reused with a different payload")
    approved = db.send(
        "PO-42",
        "vote",
        expected=2,
        key="screen-19",
        now=120,
        path="panel",
        seat="director",
        actor="Ivo",
    )
    assert approved.pending == ("sign",)
    assert db.inbox("compliance") == []
```

Once quorum is reached, the third seat disappears. A retry returns its original receipt even if the case has since moved. Use get for the current state. A stale revision on a different command raises Conflict. Refresh the form and ask the operator to check the new state.

## Finish and replay

```python
with Store(file) as db:
    db.send(
        "PO-42",
        "vote",
        key="sign",
        expected=3,
        now=130,
        path="sign",
        seat="buyer",
        actor="Nora",
    )
    delivery = db.claim(131)
    assert delivery["name"] == "reserve"
    waiting = db.settle(delivery, now=132, success=True)
    token = waiting.data["active"]["response"]["token"]
    done = db.send(
        "PO-42",
        "signal",
        expected=waiting.revision,
        now=140,
        key="supplier-17",
        path="response",
        event="confirmed",
        token=token,
        value=True,
    )
    assert done.status == "completed"
    assert db.replay("PO-42") == done
folder.cleanup()
```

This example simulates a reservation by acknowledging it. A worker should acknowledge only after the destination confirms success. Replay uses saved commands and pinned definitions. It never invokes handlers. It checks consistency with each recorded result. Protect the database, backups and identities externally.

## Read the audit trail

Each history item contains the command key, decoded request and resulting snapshot. Actor IDs for votes and reasons for cancellation and migration are stored in the commands. A raw payload may contain confidential data. Minimize what you store and apply your retention policy to the database and backups.
