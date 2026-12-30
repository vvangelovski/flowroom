"""Pure Python stages. Routes can come from any application."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Stage:
    seats: tuple[str, ...]
    need: int

    def __post_init__(self):
        if (
            not self.seats
            or len(set(self.seats)) != len(self.seats)
            or not all(s.isidentifier() for s in self.seats)
            or type(self.need) is not int
            or not 1 <= self.need <= len(self.seats)
        ):
            raise ValueError("Invalid seats or quorum")

    def snapshot(self):
        return {"seats": list(self.seats), "need": self.need}


def quorum(n: int, *seats: str) -> Stage:
    return Stage(seats, n)


def first(*seats: str) -> Stage:
    return quorum(1, *seats)


def everyone(*seats: str) -> Stage:
    return quorum(len(seats), *seats)


@dataclass(frozen=True, slots=True)
class Sequence:
    intake: Stage
    routine: Stage
    flagged: Stage
    final: Stage

    def select(self, *, flagged: bool) -> dict:
        if type(flagged) is not bool:
            raise ValueError("Expected a boolean branch")
        return {
            k: v.snapshot()
            for k, v in (
                ("intake", self.intake),
                ("panel", self.flagged if flagged else self.routine),
                ("final", self.final),
            )
        }


def advance(plan: dict, stage: str, completed: set[str]) -> str:
    """Use named seats to avoid counting repeated votes."""
    rule = plan[stage]
    if not completed.issubset(rule["seats"]):
        raise ValueError("Unknown seat")
    if len(completed) < rule["need"]:
        return stage
    return {"intake": "panel", "panel": "final", "final": "waiting"}[stage]
