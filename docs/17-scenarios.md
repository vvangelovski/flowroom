# Test a year of work in seconds

Scenario applies real transitions to an in-memory snapshot. It never sleeps, starts a worker or sends an external request.

## Build a scenario

Choose the high-value procurement path.

```python
from flowroom import Scenario, Flow, task, first, end
from flowroom.samples import example
from flowroom.cli import simulate

s = Scenario(example("procurement")).given(high=True)
s.expect("panel")
```

## Exercise a timeout

Advance processes intermediate deadlines in order. The supervisor returns the case to the panel.

```python
s.advance(days=1).expect("escalate")
s.approve("supervisor", by="Ops").expect("panel")
```

## Collect independent votes

Specify path when the same seat appears in multiple branches.

```python
s.approve("finance", by="F").approve("director", by="D")
s.expect("sign").approve("buyer", by="B").expect("reserve")
```

## Inject a failed delivery

Deliver simulates a claim and its settlement. The next attempt waits for the retry time.

```python
s.deliver("reserve", fail=True).advance(seconds=1)
s.deliver("reserve").expect("response")
```

## Replay a callback

A negative callback enters investigation. An operator can return to a new wait activation.

```python
s.signal("response", False).expect("investigate")
s.approve("supervisor", by="Ops").signal("response", True).assert_completed()
```

## Save a regression case

Use JSON for Studio import or a future test. Remove business data before sharing.

```python
import json

trace = json.loads(json.dumps(s.export()))
assert simulate(trace)[-1] == s.state.data
```

## Enumerate a finite model

Each eligible seat gets a distinct synthetic identity. Review the visited path and action pairs.

```python
review = Flow("repair", 1, "check", check=task(first("A", "B"), "ok"), ok=end())
report = review.explore()
report.assert_no_deadlocks()
report.assert_all_tasks_reachable()
assert ("check", "vote") in report.transitions
```

## Recognize inconclusive results

The explorer fails a no-deadlocks assertion if a budget was reached. Inspect errors and deadlocks for command traces.

```python
limited = review.explore(max_states=1)
assert limited.truncated
try:
    limited.assert_no_deadlocks()
except AssertionError:
    pass
else:
    raise AssertionError("Incomplete search reported success")
```

## What is covered

Pass cases as a sequence of fact dictionaries. The explorer tries task votes, boolean messages, the next timer and effect delivery. Enable failures to include rejected deliveries. It retains revisions and clocks, so loops can exhaust the limit. External identities, arbitrary message values, cancellation, policies, scheduler interleavings and administrative recovery remain outside this model. A successful result only describes the generated traces.

Install requirements-lab.txt and run `python -m pytest -q property_checks.py` for a parameterized fixture and a deterministic Hypothesis test covering both domains, voter order, stale revisions, retries and replay.
