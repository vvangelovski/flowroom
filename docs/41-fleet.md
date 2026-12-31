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
assert fleet.pulse(member, 3) == (1,)
for job in (second, last):
    fleet.finish(member, job, now=3, success=True)
assert fleet.claim(member, {"reserve"}, 4) is None
assert all(db.replay(k).status == "completed" for k in "ABC")
db.close()
```

Admissions use a shared database lock and a least-recently-served tenant order within each lane. Earlier due times and priority break ties. The current implementation scans eligible work, so benchmark backlog size before scaling it up. Per-flow caps group versions by name. Per-tenant caps span lanes. Direct Store and Dispatch claims bypass these limits. Assign tenants before starting consumers or within your publishing transaction.

## Upgrading existing workers

Standalone heartbeats, drain requests and generation-specific worker shutdown now commit before returning. Within an existing SQLite transaction the caller still owns commit or rollback. Claim and finish include the heartbeat in their own transaction. A successful heartbeat does not acknowledge a delivery.

No schema migration is required. Stop old workers before switching versions. Older SQLite connections could leave a transaction open after a standalone heartbeat or drain, even for an unknown name. Closing that connection could discard later starts and settlements visible on the same connection. Check affected runs from a fresh connection with replay and reconcile missing starts with the submitting application. Check the receiver's durable record for each run and activation token before resuming expired leases. Redelivery is possible. Deduplicate at the receiver and investigate unknown outcomes before repeating irreversible work. This update cannot reconstruct discarded writes.

Within one generation, the heartbeat retains the greatest reported poll or settlement time. A delayed pulse or retry with an earlier timestamp cannot make the worker appear older. This does not extend leases. Joining again issues a new generation with its own initial timestamp. Use consistent UTC seconds across workers. If a clock jumped into the future, reconcile live work before rejoining because replacement fences the old generation.

A stopped Worker returns zero on another run without joining the fleet. Create a fresh Worker to restart. Previously a stopped instance could supersede a replacement using the same slot name and leave the slot draining. For affected slots check the current generation, reconcile any unfinished delivery with the receiver and rejoin intentionally. No database conversion is needed.
