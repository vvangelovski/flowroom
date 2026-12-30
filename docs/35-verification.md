# Prove a mandatory approval

A repair must pass the safety gate. Start with a small graph, then deliberately break the rule. Run each chapter from top to bottom in a fresh Python 3.12+ session.

## Describe the gate

The role is open to any qualified safety reviewer. The host authenticates that person.

```python
from flowroom import Flow, end, first, task, choose, always_requires

gate = task(first("safety"), "done")
safe = Flow("repair", 1, "check", check=gate, done=end())
rule = always_requires("check")
assert safe.start().pending == ("check",)
```

## Require a proof

The verifier removes the normal continuation of the approval. No end remains reachable in the resulting graph.

```python
baseline = safe.verify([rule])
baseline.assert_valid()
assert baseline.results[0].status == "proven"
```

## Introduce a shortcut

An urgent repair now skips review. The route field has two Boolean values.

```python
candidate = Flow(
    "repair", 2, "route", route=choose("urgent", "done", "check"), check=gate, done=end()
)
result = candidate.verify([rule])
finding = result.results[0]
assert finding.status == "violated"
```

## Read the smallest evidence found

A direct route needs no votes. An empty step list still demonstrates a violation.

```python
assert finding.scenario["facts"] == {"urgent": True}
assert finding.scenario["steps"] == []
```

## Replay without a store

Check what a user would actually see at the end.

```python
from flowroom.cli import simulate

assert simulate(finding.scenario)[-1]["status"] == "completed"
```

## Compare the releases

Inspect changes to each rule before deploying.

```python
assert baseline.diff(result) == [(rule, "proven", "violated")]
```

## Enforce the rule

The default assertion requires every rule to be proven.

```python
try:
    result.assert_valid()
except AssertionError as exc:
    assert "violated" in str(exc)
else:
    raise AssertionError("Bypass accepted")
```

A proof covers successful completion in this graph. A cancellation can still happen before approval. For nested approvals, inspect the bounded result and the explored inputs. A structural result says nothing about whether a human should have been granted the role.
