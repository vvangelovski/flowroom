# Race a message against a deadline

A buyer may accept, decline or let an offer expire. The first valid command retires the entire wait. A signal arriving exactly at the deadline is late.

## Model the alternatives

Every alternative names a local successor. Event names become fact keys when a value is supplied.

```python
from flowroom import Flow, Scenario, events, task, first, end, Conflict

offers = Flow(
    "offers",
    1,
    "offer",
    offer=events(accept="order", decline="done", timeout=60, expired="done"),
    order=task(first("buyer"), "done"),
    done=end(),
)
assert offers.start().due == 60
```

## Accept once

Read the activation token from the current state. The host should authenticate the sender and bind the message to this case.

```python
case = Scenario(offers).given()
token = case.state.data["active"]["offer"]["token"]
case.send("signal", path="offer", event="accept", token=token, value="ref7")
assert case.state.data["facts"]["accept"] == "ref7"
case.expect("order").approve("buyer", by="Ada").assert_completed()
```

## Let the timer win

Moving a virtual clock runs due timers. Durable stores use a worker or an explicit sweep.

```python
expired = Scenario(offers).given().advance(seconds=60)
expired.assert_completed()
assert "accept" not in expired.state.data["facts"]
```

## Reject a late input before a sweep

The engine checks the deadline even when a worker has yet to tick.

```python
try:
    offers.apply(offers.start(), "signal", path="offer", event="accept", now=60, token=1)
except Conflict as exc:
    assert "Expired" in str(exc)
else:
    raise AssertionError("Late offer accepted")
```

## Preserve a route and diagram geometry

Coordinates refer to exported IDs. Re-extract the IDs if the workflow changes. Save geometry separately from the semantic definition.

```python
from flowroom.notation import diagram, layout, waypoints

points = {"_edge1": ((8, 10), (30, 10), (30, 80))}
xml = diagram(offers, {"offer": (30, 80, 60, 40)}, points)
assert waypoints(xml) == points
assert layout(xml)["node_offer"][2] == 60
assert Flow.from_bpmn(xml).document == offers.document
```

The interchange profile accepts a diverging event-based gateway with isolated receive tasks or message catches and at most one duration timer. A losing branch cannot have side effects. Expressions and arbitrary scripts are never evaluated.
