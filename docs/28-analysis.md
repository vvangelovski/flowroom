# Find an approval bypass

Treat a model as a set of possible histories. Explore concrete inputs before rollout, then replay one finding in isolation.

## Ask for a mandatory approval

Here the low-cost path goes straight to completion. The intended rule says every case requires a lead.

```python
from flowroom import Flow, choose, first, task, end, Team
from flowroom.cli import simulate

model = Flow(
    "purchase",
    1,
    "route",
    route=choose("large", "sign", "done"),
    sign=task(first("lead"), "done"),
    done=end(),
)
cases = [{"large": True}, {"large": False}]
report = model.analyze(cases=cases, required=["sign"])
assert report.completed == 2
assert not report.truncated
```

## Replay the smallest observed bypass

The witness contains a full definition, inputs and commands. A start can itself be the counterexample.

```python
bypass = next(f for f in report.findings if f.code == "FR205")
assert bypass.scenario["facts"] == {"large": False}
assert simulate(bypass.scenario)[-1]["status"] == "completed"
```

## Guard a release

Gate only on the checks that represent your policy. A truncated report always fails check().

```python
fixed = Flow("purchase", 2, "sign", sign=task(first("lead"), "done"), done=end())
fixed.analyze(cases=cases, required=["sign"]).check("FR205", "FR206")
```

## Test the policy boundary

A raw graph accepts an identity supplied by the host. The analyzer can show a vote that a Team would deny. Enforce the policy through a desk.

```python
team = Team({"lead": {"Ada", "Bob"}})
policy = fixed.analyze(team=team, cases=[{"requester": "Ada"}])
risk = next(f for f in policy.findings if f.code == "FR204")
assert risk.scenario["steps"][0]["actor"] == "Ada"
assert policy.completed == 1
```

## Stop an incomplete search

Set explicit state and command budgets for large graphs. Increase them or narrow the input partition when exploration truncates.

```python
short = fixed.analyze(limit=1)
assert short.truncated
try:
    short.check("FR205")
except AssertionError:
    pass
else:
    raise AssertionError("Incomplete search passed")
```

## Read the evidence

| Code | Interpretation | Suggested response |
|---|---|---|
| FR201 | Wait has no deadline | Confirm indefinite waiting is intentional |
| FR202 | Effect lacks compensation | Document external reconciliation |
| FR203 | Possible repeat | Check progress conditions |
| FR204 | Raw vote would bypass team policy | Route actions through an authorized desk |
| FR205 | Required quorum absent on completion | Correct the route and replay the case |
| FR206 | No progress under modeled actions | Check candidates, retries and operator procedures |
| FR207 | Generated action rejected | Inspect the final command and input shape |
| FR208 | Task unseen in samples | Supply more cases |
| FR209 | Upgrade rejected a reachable checkpoint | Pass `upgrade=plan` to test a migration, then inspect the rejected state |
| FR210 | Too few distinct eligible reviewers at the sampled time | Check leave cover and exclusions |

The search models finite samples and generated actions. It excludes arbitrary external inputs, staff changes during exploration, host policy code and operator repairs. A clean result applies only to the explored model. Rejected traces should fail on their final command.
