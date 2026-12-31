"""Contract automaton. Each outstanding lease lasts one logical second."""

from collections.abc import Iterator
from dataclasses import dataclass, replace


@dataclass(frozen=True)
class Order:
    stage: str = "book"
    now: int = 0
    due: int | None = 0
    leased: bool = False
    failed: int = 0
    redelivered: bool = False

    def terminal(self) -> str | None:
        return self.stage if self.stage in {"cancelled", "completed"} else None

    def edges(self, undo: bool = True) -> Iterator[tuple[str, "Order"]]:
        if self.terminal():
            return
        if self.stage == "hold":
            yield "complete", Order("completed", self.now, None)
            yield (
                "cancel",
                Order("release", self.now, self.now)
                if undo
                else Order("cancelled", self.now, None),
            )
            return
        if self.stage == "book" and not self.leased and self.due is not None:
            yield "cancel", Order("cancelled", self.now, None)
        if self.due is None:
            yield "retry", Order("book", self.now, self.now)
        elif not self.leased:
            yield "claim", replace(self, now=self.due, due=self.due + 1, leased=True)
        else:
            yield "ack", Order("hold" if self.stage == "book" else "cancelled", self.now, None)
            if self.stage == "book":
                yield (
                    "fail",
                    Order(
                        "book",
                        self.now,
                        None if self.failed else self.now + 1,
                        False,
                        self.failed + 1,
                    ),
                )
            if not self.redelivered:
                yield (
                    "lose_ack",
                    replace(self, now=self.due, due=self.due + 1, redelivered=True),
                )

    def projection(self) -> tuple:
        status = self.terminal() or (
            "blocked"
            if self.stage == "book" and self.due is None
            else "compensating"
            if self.stage == "release"
            else "running"
        )
        return (status, self.stage, self.now, self.due, self.leased, self.failed)
