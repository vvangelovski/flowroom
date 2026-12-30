# Diagnose an impossible quorum

Three qualified people may still be unable to fill three seats. A maximum matching checks whether each required role can go to a different person at the sampled time.

## Set three mandatory roles

```python
from flowroom import Flow, task, everyone, Team, end

f = Flow("sign", 1, "q", q=task(everyone("safety", "audit", "legal"), "done"), done=end())
```

## Model an overlapping roster

```python
roster = {"safety": {"A"}, "audit": {"A"}, "legal": {"B", "C"}}
assert len(set.union(*roster.values())) == 3
```

## Count usable seats

```python
from flowroom.analysis import capacity

assert capacity(roster) == 2
```

## Build a team

```python
team = Team({role: frozenset(names) for role, names in roster.items()})
```

## Inspect the first finding

```python
report = f.analyze(team=team)
issue = next(x for x in report.findings if x.code == "FR210")
assert issue.path == "q"
```

## Check when the problem starts

```python
assert issue.scenario["steps"] == []
```

## Inspect a dead end

```python
assert any(x.code == "FR206" for x in report.findings)
```

## Add an eligible auditor

```python
roster["audit"].add("D")
assert capacity(roster) == 3
```

## Check reassignment during matching

```python
assert capacity({"lead": {"A", "B"}, "tech": {"A"}}) == 2
```

## Verify a feasible path

```python
updated = Team({k: frozenset(v) for k, v in roster.items()})
assert f.analyze(team=updated).completed > 0
```

A feasible matching is a possibility. It does not guarantee that people choose the right seats. Examine later partial assignments, leave cover and requester exclusions before releasing a roster.
