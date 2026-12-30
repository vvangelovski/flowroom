# Reduce a failing scenario

Minimize irrelevant facts before sharing a bug. This is a greedy reduction over top-level input keys. Check every remaining value and the definition for sensitive information.

## Construct a bypass

```python
from flowroom import Flow, choose, task, first, end, minimize

f = Flow(
    "repair",
    1,
    "route",
    route=choose("urgent", "done", "sign"),
    sign=task(first("lead"), "done"),
    done=end(),
)
```

## Select a real input shape

```python
facts = {"urgent": True, "part": "seal", "ref": "local"}
policy = f.verify().requires("sign")
```

## Find a failing trace

```python
v = policy.explore(cases=[facts]).results[0]
assert v.status == "violated"
```

## Trim unrelated fields

```python
small = minimize(f, v)
assert small.scenario["facts"] == {"urgent": True}
```

## Keep the original evidence

```python
assert v.scenario["facts"] == facts
```

## Reproduce the failure

```python
from flowroom.cli import simulate

assert simulate(small.scenario)[-1]["status"] == "completed"
```

## Export a regression test

```python
source = small.pytest("repairs", "repair")
assert "seal" not in source
```

## Check the generated syntax

```python
compile(source, "test_repair.py", "exec")
```

## Correct the graph

```python
fixed = Flow("repair", 2, "sign", sign=task(first("lead"), "done"), done=end())
fixed.verify().requires("sign").explore(cases=[small.scenario["facts"]]).assert_valid()
```

## Compare the claim

```python
assert v.rule == fixed.verify().requires("sign").rules[0]
```

The verifier explores traces breadth first within its budgets. Minimization preserves the rule and reason. The specific path may change. Supply the original team and exploration options if behavior depends on them.
