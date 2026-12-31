# Assign a review during leave

A team lead needs to cover a holiday, keep the requester out of the approval chain and redistribute unclaimed work. Use host-authenticated IDs throughout.

## Calculate a business deadline

Working hours use local weekdays and explicit holidays. The host must have time zone data. Calendar returns a timestamp. Convert to seconds relative to task entry before constructing a relative timeout.

```python
from datetime import UTC, date, datetime
from flowroom import Calendar, Cover, Team, Store
from flowroom.samples import example

calendar = Calendar(holidays=frozenset({date(2026, 1, 5)}))
start = int(datetime(2026, 1, 2, 16, tzinfo=UTC).timestamp())
due = calendar.due(start, hours=2)
assert datetime.fromtimestamp(due, UTC).day == 6
```

## Define leave cover

Cover replaces a group member during the half-open interval. It does not change an existing assignment.

```python
team = Team(
    {"safety": frozenset({"A", "B", "C"}), "manager": frozenset({"A", "M"})},
    supervisors=frozenset({"lead"}),
    covers=(Cover("safety", "C", "D", 2, 10),),
)
assert team.candidates("safety", 2) == {"A", "B", "D"}
assert "C" in team.candidates("safety", 10)
```

## Exclude the requester

The default excluded fact is requester. Supply other keys through Team.exclude.

```python
db = Store()
db.start("M", example(), high=False, requester="B")
assert not team.queue(db, "B", now=3)
assert team.queue(db, "D", now=3) == [("M", "routine", "safety", None)]
```

## Balance work

Provide trusted workload counts. Recommendation is advisory and claims still require the current revision.

```python
choice = team.recommend(db, "M", "routine", "safety", now=3, loads={"A": 0, "D": 5})
assert choice == "A"
```

## Claim a seat

Create a fresh desk for the current authorization time on each request.

```python
args = dict(run="M", actor="A", path="routine", seat="safety", key="take", expected=1, now=3)
desk = team.desk(db, now=3)
assert desk.act(action="assign", reason="on shift", **args).revision == 2
```

## Delegate during leave

Both the current owner and the target must pass policy checks.

```python
transfer = args | dict(key="handoff", expected=2)
desk.act(action="delegate", to="D", reason="coverage", **transfer)
assert not team.queue(db, "A", now=3)
```

## Release an assignment

When coverage expires a supervisor can clear the unvoted seat. D still owns the assignment, but cannot vote at second 10. The earlier desk also denies a retry of the transfer because its target is no longer eligible.

```python
try:
    desk.act(
        "M", "vote", actor="D", path="routine", seat="safety", key="late", expected=3, now=10
    )
except PermissionError:
    assert db.get("M").revision == 3
else:
    raise AssertionError("Expired cover accepted")

try:
    desk.act(action="delegate", to="D", reason="coverage", authorize_at=10, **transfer)
except PermissionError:
    assert db.get("M").revision == 3
else:
    raise AssertionError("Expired delegate received a receipt")

later = team.desk(db, now=10)
release = args | dict(actor="lead", key="clear", expected=3, now=10)
assert later.act(action="release", reason="leave ended", **release).revision == 4
```

## Separate duties

Bulk actions return a result or access error per command. Successful rows stay committed. A signer from a completed task cannot also approve the next stage under the default policy.

```python
commands = [args | dict(actor=a, key=a, action="vote", expected=4, now=10) for a in ("B", "A")]
results = dict(later.bulk(commands))
assert isinstance(results["B"], PermissionError)
assert results["A"].pending == ("sign",)
assert not later.inbox("A", "manager") and later.inbox("M", "manager")
db.close()
```

## Bind decisions to the correct time

The host supplies nonnegative integer UTC seconds from a trusted clock. Cover includes its start and excludes its end. For a new command set `now` to the current decision time. Team and Review desks recheck the caller, a proposed delegate and, on a fresh vote, earlier voters on that active task. A retained desk cannot move the policy clock behind its construction time or the stored case clock. A new command with an older timestamp conflicts if the actor is otherwise eligible.

For a lost response keep the original command, key, revision and `now`. Supply the current decision time as `authorize_at`, or build a fresh desk with that time. The later time is for authorization only and must be at least the original command time. Only an old revision may use a later decision time. Access denial can prevent retrieval of a previously successful receipt. An identical request repeated with both the original desk and original time supplies no evidence that real time has passed. No wall clock is read automatically.

Build a new desk for each request with the current roster, supervisor list, directory and policy. Inbox, suggestion and direct permission reads use the desk's construction time. A retained desk cannot discover a replacement Team or Directory. Custom Desk callbacks still own their policy clock. External policy updates and store writes do not share a lock. A host requiring atomic revocation must coordinate them in a shared transaction.

Expiry leaves ownership intact. Have a supervisor release an unvoted seat or withdraw a revoked vote from an active panel, record the reason, then reload the revision. Reconcile already completed approvals separately. Never bypass denial by resending through the trusted Store API.

## Limits

The team queue caps each seat at 1,000 visible rows. Its policy checks read history and can be expensive. Use an indexed application projection for large teams. Treat leave dates, memberships and supervisor permissions as privileged inputs. Use distinct task paths for distinct duties. Model escalation as a timeout edge to another task, then give that task its own deadline.
