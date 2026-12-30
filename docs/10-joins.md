# Choose reviewers at runtime

A purchase may require checks from a subset of departments. Use a task quorum for seats on one task. Use a join when each department has its own workflow.

```python
from flowroom import Flow, first, task, end, join, Conflict

check = Flow("check", 1, "review", review=task(first("lead"), "ok"), ok=end())
purchase = Flow(
    "purchase",
    1,
    "checks",
    checks=join(
        then="done", enabled_by="teams", need=2, risk=check, legal=check, pricing=check
    ),
    done=end(),
)
s = purchase.start(teams=["legal", "pricing", "risk"])
for now, team in enumerate(["risk", "legal"], 1):
    s = purchase.apply(
        s, "vote", now=now, actor=team, seat="lead", path=f"checks/{team}/review"
    )
assert s.status == "completed" and not s.pending
```

The second completed branch retires the remaining work, including timers. An old pricing response must reload its case. Distinct voters are enforced within one task. If different branches must have different reviewers, enforce that in the host.

```python
try:
    purchase.start(teams=["legal"])
except Conflict:
    pass
else:
    raise AssertionError("An impossible quorum must fail")
```

Omit need to wait for all enabled branches. Omit enabled_by to start all declared branches. Supply a nonempty list of unique known names. Early joins cannot contain effects because cancelling a sibling would leave an ambiguous external outcome. Place the reservation after the join.
