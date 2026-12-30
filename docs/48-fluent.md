# Build a verification policy

A release gate is easier to reuse when every step returns an immutable specification. Start with structural rules and opt into sampled evidence deliberately.

## Create a two-stage workflow

```python
from flowroom import Flow, task, first, effect, end

f = Flow(
    "order",
    1,
    "approve",
    approve=task(first("buyer"), "hold"),
    hold=effect("reserve", "done", undo="release"),
    done=end(),
)
```

## Start a check list

```python
checks = f.verify()
assert checks.rules == ()
```

## Require the buyer

```python
required = checks.requires("approve")
assert len(required.rules) == 1
```

## Add an undo obligation

```python
structural = required.requires_compensation()
structural.explore().assert_valid()
```

## Check for duplicate declarations

```python
assert required.requires("approve") == required
```

## Identify an unarmed wait

```python
missing = checks.requires_deadlines().explore()
assert missing.results[0].status == "violated"
```

## Inspect the activation

```python
witness = missing.results[0].scenario
assert witness["steps"] == []
```

## Check requester exclusion

```python
risk = checks.forbids_self_approval().explore(cases=[{"requester": "R"}])
assert risk.results[0].status == "violated"
```

## Supply a team

```python
from flowroom import Team

team = Team({"buyer": frozenset({"R", "A"})})
checks.forbids_self_approval().explore(team=team).assert_valid()
```

## Combine policies without mutating the source

```python
assert len(structural.completes().rules) == 3
assert checks.rules == ()
```

The team guarantee is scoped to the desk. Calls made directly to the core are trusted. Compensation checks validate declarations. Test the external handler and its idempotency separately.
