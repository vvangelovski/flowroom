# Turn a violation into a regression test

A procurement requester is also a member of the finance team. Check whether policy enforcement stops them from approving their own order.

## Set up an order

The plain transition API accepts trusted inputs from your application.

```python
from flowroom import Flow, Team, task, end, first, never_self_approves

workflow = Flow("order", 1, "approve", approve=task(first("finance"), "done"), done=end())
policy = never_self_approves()
facts = {"requester": "Jo"}
assert workflow.start(**facts).status == "running"
```

## Look for self-approval

The verifier tries the requester as a voter.

```python
v = workflow.verify([policy], cases=[facts]).results[0]
assert v.status == "violated"
assert v.scenario["steps"][0]["actor"] == "Jo"
```

## Generate a test

Use a Python module that exports the graph. Review generated source before saving it.

```python
source = v.pytest(module="orders.models", name="workflow")
assert "from orders.models import workflow as model" in source
compile(source, "test_order.py", "exec")
```

## Run the trusted example

This demonstration builds the test from the local graph only.

```python
import sys
from types import ModuleType

demo = ModuleType("approval_example")
demo.workflow = workflow
sys.modules[demo.__name__] = demo
ns = {}
exec(v.pytest("approval_example"), ns)
assert callable(ns["test_separation_regression"])
```

## Observe the failure

The test should fail until the host enforces the rule.

```python
try:
    ns["test_separation_regression"]()
except AssertionError as error:
    assert "violated" in str(error)
else:
    raise AssertionError("Regression was missed")
del sys.modules["approval_example"]
```

## Check the policy boundary

Team excludes the current requester by default. Route every vote through the desk to rely on that guarantee.

```python
team = Team({"finance": frozenset({"Jo", "Sam"})})
workflow.verify([policy], cases=[facts], team=team).assert_valid()
```

## Test the actual queue

Visibility checks complement verification. The write endpoint must enforce the same policy.

```python
from flowroom import Store

with Store() as db:
    db.start("po", workflow, **facts)
    assert team.queue(db, "Jo", now=0) == []
    assert team.queue(db, "Sam", now=0)[0][0] == "po"
```

The generated test reruns verification against the graph with the witness facts and initial time. It uses strict assertions and failure exploration. Supply your Team and custom budgets in the generated test for application-specific policy checks. Direct calls to Store.send can bypass desk permissions.
