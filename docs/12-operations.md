# Protect approvals and diagnose stalls

Authenticate the caller in your application. Bind the resulting stable identity to Desk. The policy receives actor, action, run, path and seat. Treat Store methods as trusted administrative access.

```python
from flowroom import Store, Desk
from flowroom.samples import example

rights = {("Ada", "audit"), ("Lin", "quality")}


def allowed(actor, action, run, path, seat):
    return (run, path) == ("M1", "panel") and action == "vote" and (actor, seat) in rights


with Store() as db:
    db.start("M1", example(), high=True)
    desk = Desk(db, allowed)
    assert desk.inbox("Ada", "audit") and not desk.inbox("Lin", "audit")
    desk.act("M1", "vote", actor="Ada", seat="audit", path="panel", key="a", expected=1, now=1)
    rights.remove(("Ada", "audit"))
    try:
        desk.act(
            "M1", "vote", actor="Lin", seat="quality", path="panel", key="b", expected=2, now=2
        )
    except PermissionError:
        assert db.get("M1").revision == 2
    else:
        raise AssertionError("Prior vote was revoked")
    assert db.trace("M1")[-1]["action"] == "vote"
    assert "flowroom_runs 1" in db.prometheus(2)
    assert db.metrics(2)["assignments"] == 2
```

## Resolve a revoked vote

Review the prior vote, authorize a supervisor for withdraw and record a reason on the affected seat. Reload the revision and collect a new vote. If an assigned reviewer leaves before voting, authorize a supervisor to issue release with a reason. Assign claims a seat for the caller. Delegate requires a reason and a target identity in `to` with vote permission. Desk checks previous votes before another vote on the same task. A completed task stays completed. External permission changes are separate from the store revision. Use a shared transaction and lock policy records when atomic revocation is required.

## Triage

For SQLite use `python -m flowroom metrics FILE NOW` with integer seconds, then `python -m flowroom trace FILE RUN`. Confirm the file exists before opening it. For PostgreSQL use the same store methods shown above.

| Signal | First check |
|---|---|
| timer_lag_seconds increases | Confirm sweep is scheduled and the clock is correct |
| effect_ready grows with expired_leases | Check worker heartbeats and destination availability before redelivery |
| retries rises | Inspect handler errors and destination deduplication |
| Work is missing from the inbox | Check owner, previous votes, membership and deadlines |

Metrics aggregate projected status, lease and retry rows and query counts separately. No snapshot bodies are decoded on a scrape. Treat them as approximate gauges during writes. Cache scrapes on large installations. Trace omits facts and actor names but exposes workflow paths. Restrict access to it and keep full history private.
