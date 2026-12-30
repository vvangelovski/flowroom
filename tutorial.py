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
