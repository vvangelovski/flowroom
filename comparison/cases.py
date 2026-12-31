"""Fixed inputs and independent expected pending steps after each commit."""

from typing import NamedTuple


class Case(NamedTuple):
    domain: str
    high: bool
    actors: tuple[str, ...]
    expected: tuple[str, ...]

    @property
    def key(self):
        return self.domain + ("-high" if self.high else "-routine")


CASES = (
    Case("maintenance", False, ("quality", "manager"), ("routine", "sign", "completed")),
    Case(
        "maintenance",
        True,
        ("safety", "audit", "manager"),
        ("panel", "panel", "sign", "completed"),
    ),
    Case("procurement", False, ("finance", "buyer"), ("routine", "sign", "completed")),
    Case(
        "procurement",
        True,
        ("director", "finance", "buyer"),
        ("panel", "panel", "sign", "completed"),
    ),
)
