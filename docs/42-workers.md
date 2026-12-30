# Run a worker from Python

Give the worker a connection factory and a dictionary of handlers. This demo uses a disposable SQLite file shared by threads.

## Use a file per service

An in-memory SQLite connection is private to its creator.

```python
from tempfile import TemporaryDirectory
from pathlib import Path
from flowroom import Store, Worker, Flow, effect, end, Dispatch

root = TemporaryDirectory()


def connect():
    return Store(Path(root.name) / "queue.db")


flow = Flow("delivery", 1, "reserve", reserve=effect("book", "done"), done=end())
with connect() as db:
    Dispatch(db, "stock").publish("order", flow)
    assert db.get("order").pending == ("reserve",)
```

## Define the provider contract

Real integrations need a durable deduplication key. This set only illustrates identity in one process.

```python
seen = set()


def book(run, token):
    seen.add((run, token))


assert not seen
```

## Select only supported versions

Each slot polls the supplied lanes in rotation.

```python
worker = Worker(
    connect,
    {"book": book},
    name="warehouse",
    concurrency=2,
    queues=("stock",),
    versions={("delivery", 1)},
    clock=lambda: 1,
)
assert worker.run(once=True) == 1
```

## Check the result

One pass attempts at most one delivery per slot.

```python
assert len(seen) == 1
assert worker.run(once=True) == 0
with connect() as db:
    assert db.replay("order").status == "completed"
```

## Handle a failing service

With an error callback the worker records a failed attempt and can continue.

```python
with connect() as db:
    db.start("later", flow)


def unavailable(run, token):
    raise TimeoutError(run)


errors = []
retry = Worker(connect, {"book": unavailable}, clock=lambda: 2)
assert retry.run(once=True, on_error=errors.append) == 1
assert isinstance(errors[0], TimeoutError)
```

## Check retry timing

Always inspect the next due time. A timeout may hide a successful call.

```python
with connect() as db:
    state = db.get("later")
    assert state.status == "running" and state.due > 2
```

## Stop cleanly

Call stop from a supervisor. The service waits for active handlers. Use finite provider timeouts.

```python
retry.stop()
assert retry.run(once=True) == 0
root.cleanup()
```

Pass a tracer with start_as_current_span and a meter with create_counter to collect handler spans and a delivery counter. Labels are lane and success. The worker sends heartbeats on polls and settlement. It has no background renewal during a slow handler. Set the lease above the provider timeout or implement explicit renewal using a separate connection and a manual Fleet claim.
