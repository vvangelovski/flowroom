# Replace a failed worker

A worker loses contact with the database after sending a reservation. Keep the same provider key when another worker takes over.

## Create a reservation

Here the lease lasts five seconds.

```python
from flowroom import Fleet, Flow, Store, effect, end, Conflict

db = Store()
fleet = Fleet(db)
model = Flow("booking", 1, "reserve", reserve=effect("book", "done"), done=end())
db.start("R", model)
old = fleet.join("slot", 0)
job = fleet.claim(old, {"book"}, 0, lease=5)
assert job["run"] == "R"
```

## Record the provider outcome

Use persistent storage for this in a real integration.

```python
provider = {(job["run"], job["token"]): "confirmed"}
assert len(provider) == 1
```

## Replace the worker

A replacement with the same name receives a new generation. Choose unique names across live processes.

```python
new = fleet.join("slot", 1)
assert old != new
assert fleet.claim(old, {"book"}, 1) is None
```

## Reject the late result

The previous generation cannot settle through Fleet.

```python
try:
    fleet.finish(old, job, now=1, success=True)
except Conflict as exc:
    assert "superseded" in str(exc)
else:
    raise AssertionError("Stale worker accepted")
```

## Wait for expiry

An unexpired lease remains reserved.

```python
assert fleet.claim(new, {"book"}, 4) is None
again = fleet.claim(new, {"book"}, 5)
assert again["lease"] != job["lease"]
```

## Consult the provider

The activation token stays stable across lease generations.

```python
assert provider[(again["run"], again["token"])] == "confirmed"
assert fleet.finish(new, again, now=6, success=True).status == "completed"
```

## Check history

A replacement can recover delivery without duplicating the external reservation.

```python
assert db.replay("R") == db.get("R")
assert len(provider) == 1
db.close()
```

Use synchronized clocks with one integer time unit across the deployment. Fencing protects database transitions. External calls still require provider idempotency. When the provider cannot confirm an ambiguous result, suspend the integration and reconcile before retrying.
