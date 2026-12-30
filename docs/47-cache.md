# Bound the lifetime of input caches

Caching start snapshots is opt-in. Use JSON inputs from the same trust boundary. Avoid caching private data across requests. The size is a count of entries, so cap input bytes separately.

## Select a small cache

```python
from flowroom.samples import example

f = example()
plan = f.compile(cache_size=2)
```

## Reuse a repeated input

```python
a = plan.start(high=True)
assert a == plan.start(high=True)
```

## Separate distinct inputs

```python
b = plan.start(high=False)
assert a.pending != b.pending
```

## Separate clock values

```python
assert plan.start(now=1, high=True).due == a.due + 1
```

## Exercise eviction

```python
assert plan.start(high=False) == b
```

## Use nested JSON

```python
s = plan.start(high=False, parts=["valve"])
assert s.data["facts"]["parts"] == ["valve"]
```

## Discard a local edit

```python
s.data["facts"]["parts"].clear()
assert plan.start(high=False, parts=["valve"]).data["facts"]["parts"] == ["valve"]
```

## Release retained inputs

```python
plan.clear()
assert plan.start(high=False) == b
```

## Choose uncached execution

```python
assert f.compile().start(high=True) == a
```

## Reject ambiguous clocks

```python
from flowroom import Conflict

try:
    plan.start(now=True, high=True)
except Conflict:
    pass
else:
    raise AssertionError
```

Clearing a cache does not revoke an already-issued snapshot. For a changed definition publish a new version and construct another plan. The PostgreSQL store separately reuses the static SQL and parameters for identical empty-input starts. Every insert still checks the actual case key.
