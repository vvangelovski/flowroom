# Feed another Room from a case

Use a separate projection cursor per consumer and case. The example models a ticket system that replaces its open assignments and an audit sink that retains each revision.

## Open a repair

Rooms uses the same Store instance as the desk. No other Room is required for the protocol examples.

```python
from flowroom import Rooms, Store, Team
from flowroom.samples import example

db = Store()
rooms = Rooms(db)
db.start("P7", example(), high=False)
desk = Team({"safety": {"Ana"}}).desk(db, now=1)
assert rooms.viewroom(desk, "Ana", "safety")[0]["path"] == "routine"
assert not rooms.viewroom(desk, "Bob", "safety")
```

## Replace a ticket projection

A real upsert should check revision and write rows in one transaction. Newer state wins if a page is replayed.

```python
tickets = {}


def replace(run, revision, rows):
    if revision > tickets.get(run, (0,))[0]:
        tickets[run] = (revision, rows)


cursor = rooms.ticketroom("P7", replace)
assert cursor == 1
assert len(tickets["P7"][1]) == 2
```

## Upload an offline vote

Construct commands on the server after validating the offline envelope. Supply a trusted receipt time and the authenticated actor. Preserve that time on retries.

```python
command = dict(run="P7", path="routine", seat="safety", key="device.1", expected=1, now=1)
outcomes = list(rooms.fieldroom(desk, "Ana", [command]))
assert outcomes[0][1].pending == ("sign",)
```

## Resume after a checkpoint

Advance the cursor only after the consumer commits. The old open assignments disappear on replacement.

```python
cursor = rooms.ticketroom("P7", replace, after=cursor)
assert cursor == 2
assert tickets["P7"][1][0][1] == "manager"
```

## Append once per revision

The audit projection includes action, status and open paths. Keep full case facts in the source system.

```python
ledger = {}


def append(run, rev, body):
    ledger.setdefault((run, rev), body)


for _ in range(2):
    assert rooms.ledgerroom("P7", append) == 2
assert len(ledger) == 2
assert ledger["P7", 2]["action"] == "vote"
db.close()
```

Ticketroom, Ledgerroom, Viewroom and Fieldroom names here describe host-supplied integration contracts. The comparison package also contains an actual Django desk. Its older workflow planner uses a separate schema. Backroom Value and Frontroom DataBlock bridges need their own configured Django installation.
