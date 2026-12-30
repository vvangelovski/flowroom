# Flowroom · First response and quorum

Place the flowroom folder on the Python path. These blocks run with Python 3.12 and the standard library. Only the optional runtime and models need Django. Run in one interpreter.

Use your own branch condition. The maintenance supervisor wants intake, review and manager sign-off in sequence. A routine inspection can use either specialist. Urgent repairs require two of three.

```python
from flowroom.stages import Sequence, advance, everyone, first, quorum

inspection = Sequence(
    intake=everyone("intake"),
    routine=first("safety", "quality"),
    flagged=quorum(2, "safety", "quality", "audit"),
    final=everyone("manager"),
)
ordinary = inspection.select(flagged=False)
urgent = inspection.select(flagged=True)
assert advance(ordinary, "panel", {"quality"}) == "final"
assert advance(urgent, "intake", {"intake"}) == "panel"
assert advance(urgent, "panel", {"quality"}) == "panel"
assert advance(urgent, "panel", {"quality", "audit"}) == "final"
assert advance(urgent, "final", {"manager"}) == "waiting"
```

The caller stores the selected plan and the completed seats. The pure function receives the current stage and a set of seats, so reporting one seat twice does not reach quorum. Human identity and permission checks belong to the execution layer. The combined lab uses Ticketroom for this.

A small router can also supply a decision to the original all-role API without installing Decisionroom.

```python
from dataclasses import dataclass
from enum import StrEnum
from flowroom import Workflow, all_of


class Risk(StrEnum):
    REPAIR = "repair"


@dataclass
class Result:
    route: Risk

    def explain(self):
        return "Repairs require inspection"


class LocalRules:
    routes = Risk

    def decide(self, text: str):
        return Result(Risk.REPAIR)


class Repair(Workflow[str, Risk]):
    policy = LocalRules()
    version = 1
    approvals = {Risk.REPAIR: all_of("inspector", "manager")}


assert Repair.required("belt") == ("inspector", "manager")
```
