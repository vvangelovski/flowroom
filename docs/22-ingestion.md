# Import a backlog safely

During a migration, stream rows and make every case identifier reproducible. The default capacity is 250 records per chunk. Limit chunk size when payloads are large.

## Define the import contract

Persist the source identifier in the input. Keep the initial facts and definition version when repeating an import.

```python
from flowroom import Store, Conflict
from flowroom.samples import example

model = example("procurement")


def orders(n):
    for i in range(n):
        yield f"po-{i}", {"high": i % 2 == 0, "source": i}


db = Store()
assert list(orders(1)) == [("po-0", {"high": True, "source": 0})]
```

## Bound each transaction

Consume the iterator to execute the import. Receipt order follows the source.

```python
ids = [s.data["facts"]["source"] for s in db.bulk(model, orders(9), size=3)]
assert ids == list(range(9))
assert len(db.inbox("compliance")) == 5
```

## Resume the same feed

Adaptive sizing halves a slow chunk above 200 ms and doubles a fast one below 50 ms, within 1–10,000 items. Choose fixed sizes for repeatable measurements.

```python
again = list(db.bulk(model, orders(12), size=2, adaptive=True))
assert len(again) == 12
assert db.metrics(0)["events"] == 12
```

## Isolate a changed row

A changed fact is a conflict. Reconcile it with the source system before issuing a new business command.

```python
changed = [("po-0", {"high": False}), ("po-12", {"high": True})]
problem, accepted = db.bulk(model, changed, atomic=False)
assert isinstance(problem, Conflict)
assert accepted == db.get("po-12")
db.close()
```

## Cap the connection count

Give each chunk a fresh connection. At most twice the worker count of chunks is queued. Disjoint input identifiers avoid concurrent reordering for a single case.

```python
from flowroom.pipeline import parallel_bulk
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as root:
    path = Path(root) / "orders.db"
    Store(path).close()
    results = parallel_bulk(lambda: Store(path), model, orders(16), size=4, workers=2)
    assert [s.data["facts"]["source"] for s in results] == list(range(16))
    with Store(path) as check:
        assert check.metrics(0)["runs"] == 16
```

Atomicity covers one chunk. Another chunk can commit after a worker fails. Reuse the same input and keys on restart. SQLite still serializes writers. Measure contention before increasing concurrency.
