"""Finance cover [1,3), supervisor can release or withdraw."""

from collections.abc import Iterator
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Case:
    version: int = 1
    owner: str = "A"
    finance: str = ""
    clock: int = 1
    due: int = 5
    complete: bool = False

    def edges(
        self, keep: bool, restart: bool, late: bool = False
    ) -> Iterator[tuple[str, "Case"]]:
        if self.complete:
            return
        if self.version == 1:
            yield (
                "upgrade",
                replace(
                    self,
                    version=2,
                    due=self.clock + 7 if restart else self.due,
                    finance=self.finance if keep else "",
                ),
            )
        if self.clock == 1:
            yield "expiry", replace(self, clock=3)
        covered = self.clock < 3 + int(late)
        if self.finance:
            if self.finance != "D" or covered:
                yield "director", replace(self, complete=True)
            elif not covered:
                yield "withdraw", replace(self, finance="", owner="")
        elif self.owner == "A":
            yield "vote-A", replace(self, finance="A")
            if covered:
                yield "delegate", replace(self, owner="D")
        elif self.owner == "D":
            if covered:
                yield "vote-D", replace(self, finance="D")
            else:
                yield "release", replace(self, owner="")
        elif not covered:
            yield "vote-C", replace(self, finance="C")


def return_rule(released: bool) -> str:
    """Chapter 29 resets earlier holders on release, not on a label edit."""
    return "accepted" if released else "Delegation cycle"
