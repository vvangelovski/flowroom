# Understand verification limits

Choose which claims can block a release. An observed violation carries a trace. A bounded result describes the explored inputs. An inconclusive result tells you to check limits, loops or rejected commands.

## Check a deadline

An activated task arms a timer. Real delivery still depends on a scheduler.

```python
from flowroom import (
    Flow,
    first,
    task,
    end,
    effect,
    deadlines_are_reachable,
    eventually_completes,
    compensation_is_complete,
    always_requires,
)

f = Flow(
    "refund",
    1,
    "approve",
    approve=task(first("buyer"), "done", timeout=90, expired="done"),
    done=end(),
)
f.verify([deadlines_are_reachable()]).assert_valid()
```

## Check timeout semantics

A reachable timeout does not guarantee a vote.

```python
miss = f.verify([always_requires("approve")]).results[0]
assert miss.status == "violated"
assert miss.scenario["steps"][-1]["action"] == "tick"
```

## Check progress

The structural progress check assumes fair ticks, available voters and a sequential acyclic fragment.

```python
f.verify([eventually_completes()]).assert_valid()
```

## Detect a missing undo

A charge can require a refund even when users never see the compensating step.

```python
charge = Flow("payment", 1, "charge", charge=effect("debit", "done"), done=end())
assert charge.verify([compensation_is_complete()]).results[0].status == "violated"
```

## Declare the reverse action

This checks the declaration. Test the handler separately against the payment service.

```python
fixed = Flow("payment", 2, "charge", charge=effect("debit", "done", undo="refund"), done=end())
fixed.verify([compensation_is_complete()]).assert_valid()
```

## Constrain the search

Set a small limit to demonstrate uncertainty.

```python
r = f.verify([always_requires("approve")], limit=1)
assert r.truncated and r.results[0].status == "inconclusive"
```

## Allow bounded checks intentionally

Only use this on a representative input set. Even this mode rejects inconclusive results.

```python
from flowroom import never_self_approves

sample = f.verify([never_self_approves()], cases=[{}])
assert sample.results[0].status == "bounded"
sample.assert_valid(allow_bounded=True)
```

Choose nodes generate Boolean combinations for up to ten fields. Pass explicit facts for lists, realistic requester identities and dynamic branches. Inspect the explored state count and truncation flag. Structural proofs remain available independently of the traversal budget.
