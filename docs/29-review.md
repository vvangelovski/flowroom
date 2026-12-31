# Compose an approval policy

For a purchase order, two seats need different departments. The applicant cannot sign. Candidate resolution is host-controlled and happens when the desk authorizes a command.

## Build the policy

A task carries the quorum. The desk enforces organization-specific rules. Keep raw send access within trusted services.

```python
from flowroom import Review, Directory, Flow, Store, Team, end

rule = Review.candidates("finance", "buyer").require(2).distinct_departments()
flow = Flow("order", 1, "sign", sign=rule.node("done"), done=end())
db = Store()
db.start("PO7", flow, requester="Iva")
assert db.get("PO7").revision == 1
```

## Resolve a supervisor chain

Managers form an acyclic chain. Treat missing department data as a reason to withhold the assignment.

```python
directory = Directory(
    {"Ana": "West", "Bo": "West", "Cal": "East", "Iva": "HQ"}, {"Iva": "Ana", "Ana": "Cal"}
)
team = Team({"finance": {"Ana", "Bo", "Iva"}, "buyer": {"Bo", "Cal"}})
desk = rule.desk(db, team, directory, now=2)
assert directory.chain("Iva") == ("Ana", "Cal")
assert not desk.inbox("Iva", "finance")
```

## Recommend a lightly loaded candidate

Load is a host snapshot. Make the decision deterministic with the actor name as tie breaker.

```python
candidate = rule.suggest(desk, "PO7", "sign", "finance", ["Ana", "Bo"], load={"Bo": 5})
assert candidate == "Ana"
desk.act(
    "PO7", "vote", actor=candidate, path="sign", seat="finance", key="a", expected=1, now=2
)
assert not desk.inbox("Bo", "buyer")
```

## Limit approval to the management chain

Build a new desk per request with the current membership and time. The prior signer is rechecked before the final vote.

```python
def managers(seat, facts, org):
    return org.chain(facts["requester"])


restricted = rule.desk(db, team, directory, now=3, resolve=managers)
assert restricted.inbox("Cal", "buyer")
result = restricted.act(
    "PO7", "vote", actor="Cal", path="sign", seat="buyer", key="b", expected=2, now=3
)
assert result.status == "completed"
db.close()
```

## Forecast an escalation

This example plans a task entering at 16:00 UTC on Thursday. Its two working hours extend through 10:00 Friday.

```python
from flowroom import Calendar

start = 16 * 3600
scheduled = rule.due_in(2, escalate="manager").node("done", start=start, calendar=Calendar())
assert scheduled["timeout"] == 18 * 3600
assert scheduled["expired"] == "manager"
```

## Pin actual working windows

For variable activation times use scheduled. The definition stores UTC intervals calculated from local office hours and holidays. A later replay is independent of changes to the host timezone database. The same policy can be activated on a Thursday or Friday.

```python
from flowroom import task, first

work = rule.due_in(2, escalate="manager").scheduled("done", start=0, days=14)
policy = Flow(
    "timed", 1, "review", review=work, manager=task(first("chief"), "done"), done=end()
)
assert policy.start(now=16 * 3600).due == 34 * 3600
assert policy.start(now=40 * 3600).due == 106 * 3600
```

Extend the schedule in a new version before exhausting its finite horizon. Activation fails if there are too few scheduled hours. Keep this policy in native JSON. The simpler node method calculates a fixed interval for a known start time. ReviewDesk rejects delegation back to an earlier holder until release.

Renaming a live task during an upgrade preserves its activation token and each seat's assignment chain. If A delegates to B and the stage is renamed, B still cannot delegate back to A. An authorized release ends that chain. A new activation starts independently, even if it reuses a path.

No history conversion is necessary. Existing assignments remain recorded. Review past delegations across renamed stages for returns that older versions permitted. Resolve a disputed live assignment through an authorized release and reassignment with recorded reasons.
