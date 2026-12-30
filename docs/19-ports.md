# Integrate an existing application

Adopt one boundary at a time. Keep the application responsible for authenticating actors, validating business facts and authorizing the release of side effects. These recipes use local stand-ins and do not import another Room.

## Type a business record

The exact dataclass type is checked. Validate field values separately.

```python
from dataclasses import dataclass
from flowroom import TypedFlow, Ports, Store, Team
from flowroom.samples import example


@dataclass(frozen=True, slots=True)
class Purchase:
    high: bool


app = TypedFlow(Purchase, example("procurement"))
assert app.start(Purchase(True)).pending == ("panel",)
```

## Attach a routing policy

Adapt a Decisionroom result to JSON facts. Record the decision version and the inputs used. Pin exact outputs before retrying if the policy can change.

```python
db = Store()
ports = Ports(db)


def route(facts):
    return {"high": facts["amount"] >= 1000, "policy_version": 4}


s = ports.decide("P1", app.flow, {"amount": 350}, route, now=0)
assert s.pending == ("routine",)
```

## Provide a filtered view

Pass the same authenticated desk to a Backroom, Frontroom or Viewroom adapter. Never expose unfiltered Store rows.

```python
team = Team({"finance": frozenset({"F"}), "buyer": frozenset({"B"})})
desk = team.desk(db, now=1)
rows = list(ports.rows(desk, "F", "finance"))
assert rows[0]["run"] == "P1" and not list(ports.rows(desk, "B", "finance"))
```

## Forward an authorized action

If Ticketroom owns the ticket, validate its current owner before invoking the command. Keep a stable ticket event ID.

```python
desk.act(
    "P1", "vote", actor="F", path="routine", seat="finance", expected=1, key="ticket-1", now=1
)
assert db.get("P1").pending == ("sign",)
```

## Project a ledger entry

Use run and revision as the projection key. The sink receives action, status and pending paths.

```python
ledger = {}


def record(run, revision, payload):
    ledger.setdefault((run, revision), payload)


cursor = ports.publish("P1", record)
assert cursor == 2 and len(ledger) == 2
```

## Resume a projection

Commit the cursor after the sink has accepted the rows. Deduplicate on restart.

```python
team.desk(db, now=2).act(
    "P1", "vote", actor="B", path="sign", seat="buyer", expected=2, key="ticket-2", now=2
)
assert ports.publish("P1", record, after=cursor) == 3
assert len(ledger) == 3
```

## Invoke an external adapter

Bind the named handler to an Engineroom task or a Mailroom delivery when appropriate. This example records a local reservation.

```python
reserved = set()
assert ports.deliver(
    {"reserve": lambda run, token: reserved.add((run, token))}, clock=lambda: 3
)
assert len(reserved) == 1
```

## Correlate a response

Authenticate the callback and obtain the original activation from a trusted correlation record. This demonstration reads the only pending wait.

```python
state = db.get("P1")
token = state.data["active"]["response"]["token"]
db.send(
    "P1",
    "signal",
    expected=state.revision,
    key="callback-1",
    now=4,
    event="confirmed",
    value=True,
    token=token,
    path="response",
)
assert db.replay("P1").status == "completed"
db.close()
```

## Moving from a hand-written Django service

Identify the model field that owns state, inventory every transition and turn production edge cases into sanitized Scenario fixtures. Compare both implementations on a read-only export. Choose a single writer for cutover. Use the Django adapter inside the business transaction for atomic model changes. Keep trusted callbacks in an outbox until the writer switches. Reconcile revisions and destination keys before a rollback.

## Moving from Viewflow

Map process identifiers, task owners, gates, timers and permissions explicitly. Import only supported BPMN. Recreate application hooks as tested adapters. Compare ready tasks and final business state per case. Start new cases on Flowroom first and let unsupported in-flight processes finish on the existing system. There is no automatic conversion of Viewflow database history.
