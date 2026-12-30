# Rehearse a release without Django

Run this small acceptance drill from an installed wheel. It exercises both domains without writing any persistent data.

## Load the examples

```python
from flowroom import Store, Flow, Scenario
from flowroom.samples import example

models = [example("maintenance"), example("procurement")]
```

## Check definition round trips

```python
for f in models:
    assert Flow.load(f.document).document == f.document
```

## Check both input routes

```python
for f in models:
    Scenario(f).given(high=True).expect("panel")
    Scenario(f).given(high=False).expect("routine")
```

## Verify the final signoff

```python
for f in models:
    f.verify().requires("sign").explore(limit=100).assert_valid()
```

## Pin the current definitions

```python
db = Store()
for f in models:
    db.start(f.name, f, high=True)
```

## Inspect the scheduler

```python
assert db.get("maintenance").due == db.get("procurement").due == 86400
```

## Tick both cases

```python
db.sweep(86400)
assert all(db.get(f.name).pending == ("escalate",) for f in models)
```

## Verify both histories

```python
for f in models:
    assert db.replay(f.name) == db.get(f.name)
```

## Compare unchanged behavior under a new version

```python
for f in models:
    candidate = Flow.load(f.document | {"version": 2})
    f.compare(candidate).replay(db, [f.name]).assert_no_approval_regressions()
```

## Finish the drill

```python
assert db.metrics(86400)["events"] == 4
db.close()
```

Before an actual rollout, verify database recovery, align all readers, rehearse changed definitions and agree a stop condition. Run the standalone suite and integration labs in chapter 34. Publication and licensing are separate decisions.
