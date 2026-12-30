# Deliver an effect from asyncio

Each AsyncStore owns a single database thread. Use separate contexts for independent polling workers. Handlers run on the event loop, outside the database transaction. Let slow I/O yield so heartbeats can run.

```python
import asyncio
from flowroom import Flow, Store, effect, end
from flowroom.asyncio import AsyncStore

reserve = Flow("parts", 1, "order", order=effect("reserve", "done"), done=end())


async def main():
    deliveries = set()

    async def deliver(run, token):
        deliveries.add((run, token))

    async with AsyncStore(Store) as worker:
        await worker.start("pump", reserve)
        assert await worker.work_once(
            {"reserve": deliver}, clock=lambda: 1, lease=60, heartbeat=15
        )
        assert deliveries == {("pump", 1)}
        assert (await worker.replay("pump")).status == "completed"
        assert not await worker.work_once({}, clock=lambda: 2)


asyncio.run(main())
```

## Failure contract

Replace the set with a durable uniqueness check at the destination. The stable key is the run and activation token within a deployment. The lease can change on redelivery. A handler exception records failure and propagates. Cancellation can leave the lease for another poller after expiry. Losing a lease cannot reverse an external write.

Use `AsyncStore(PostgresStore, dsn)` after schema installation. Pass integer seconds for leases and choose a heartbeat comfortably below the lease. Use synchronized clocks. Cancelling a caller cannot interrupt a database command already running on the thread. Reconcile by key before issuing another command. On shutdown stop polling, allow active work to settle and exit the context.
