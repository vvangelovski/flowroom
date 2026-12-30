# Share a queue fairly

Two sites send repair jobs to one queue. Give both sites a turn and limit concurrent effects. A tenant is a scheduling label. Enforce data access separately.

## Prepare the queue

Install Fleet once on the database. Use independent connections in worker threads.

```python
from flowroom import Fleet, Flow, Store, effect, end

db = Store()
fleet = Fleet(db)
flow = Flow("repairs", 1, "book", book=effect("reserve", "done"), done=end())
for key in "ABC":
    db.start(key, flow)
    fleet.assign(key, "east" if key in "AB" else "west")
assert db.metrics(0)["active_leases"] == 0
```

## Register a worker

Retain the returned generation for every claim and settlement.

```python
member = fleet.join("shift", now=0)
assert fleet.members() == [("shift", 0, 0)]
```

## Skip incompatible work

Filtering happens before claiming. An unsupported service cannot burn attempts.

```python
assert fleet.claim(member, {"release"}, 0) is None
assert fleet.claim(member, {"reserve"}, 0, versions={("repairs", 2)}) is None
```

## Claim one job

Use consistent caps across all participating consumers.

```python
limits = dict(per_flow=2, per_tenant=1, lease=60)
first = fleet.claim(member, {"reserve"}, 1, **limits)
assert first["run"] == "A"
```

## Serve the other site

The second east job must wait. West has the next turn.

```python
second = fleet.claim(member, {"reserve"}, 1, **limits)
assert second["run"] == "C"
assert fleet.claim(member, {"reserve"}, 1, **limits) is None
```

## Release capacity

Here the service is simulated. Settle only after recording the provider outcome.

```python
fleet.finish(member, first, now=2, success=True)
last = fleet.claim(member, {"reserve"}, 2, **limits)
assert last["run"] == "B"
```

## Drain safely

Draining prevents new claims and allows acknowledgments for the current generation.

```python
fleet.drain("shift")
for job in (second, last):
    fleet.finish(member, job, now=3, success=True)
assert fleet.claim(member, {"reserve"}, 4) is None
assert all(db.replay(k).status == "completed" for k in "ABC")
db.close()
```

Admissions use a shared database lock and a least-recently-served tenant order within each lane. Earlier due times and priority break ties. The current implementation scans eligible work, so benchmark backlog size before scaling it up. Per-flow caps group versions by name. Per-tenant caps span lanes. Direct Store and Dispatch claims bypass these limits. Assign tenants before starting consumers or within your publishing transaction.
