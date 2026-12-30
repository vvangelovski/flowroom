# Inspect elapsed-time violations

The duration budget compares each observed graph clock with the scenario start. It cannot establish a real-world service guarantee. A scheduler or a human can always arrive later.

## Create a timed wait

```python
from flowroom import Flow, delay, end

timer = Flow("hold", 1, "pause", pause=delay(90, "done"), done=end())
```

## Check an exact boundary

```python
boundary = timer.verify().limits_duration(seconds=90).explore()
assert boundary.results[0].status == "bounded"
```

## Permit sampled evidence for a smoke test

```python
boundary.assert_valid(allow_bounded=True)
```

## Keep release assertions strict by default

```python
try:
    boundary.assert_valid()
except AssertionError:
    pass
else:
    raise AssertionError
```

## Find a missed deadline

```python
slow = timer.verify().limits_duration(seconds=89).explore()
assert slow.results[0].status == "violated"
```

## Replay the first observed failure

```python
from flowroom.cli import simulate

assert simulate(slow.results[0].scenario)[-1]["clock"] == 90
```

## Change the start time

```python
shifted = timer.verify().limits_duration(seconds=89).explore(now=100)
assert simulate(shifted.results[0].scenario)[-1]["clock"] == 190
```

## Set a longer budget

```python
timer.verify().limits_duration(days=1).explore().assert_valid(allow_bounded=True)
```

## Check two budgets independently

```python
r = timer.verify().limits_duration(seconds=10).limits_duration(seconds=120).explore()
assert [x.status for x in r.results] == ["violated", "bounded"]
```

## Exhaust the state budget

```python
small = timer.verify().limits_duration(seconds=1).explore(limit=1)
assert small.truncated and small.results[0].status == "inconclusive"
```

Time is integer seconds. Days mean 86,400 seconds. Use chapter 29 to model local working calendars. An inconclusive result needs a larger budget or a smaller scenario.
