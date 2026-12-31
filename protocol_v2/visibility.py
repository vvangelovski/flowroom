"""Read-only interpretation of the fixed east/r1 exchange."""

from typing import Literal

type Current = Literal["active", "reversed", "unknown", "conflict"]
type Decision = tuple[bool, Current]


def matches(value: object) -> bool:
    return (
        isinstance(value, dict)
        and type(value.get("revision")) is int
        and value == {"tenant": "east", "op": "r1", "revision": 1, "pin": "alpha"}
    )


def entry(value: object, seq: int, kind: str) -> bool:
    return (
        isinstance(value, dict)
        and value.keys() == {"seq", "kind", "receipt"}
        and type(value["seq"]) is int
        and value["seq"] == seq
        and value["kind"] == kind
        and matches(value["receipt"])
    )


def evaluate(receipt: object, history: object, tip: object, artifact: object) -> Decision:
    """No case names, submitted decisions, databases or repair actions."""
    if not matches(receipt) or not isinstance(history, list):
        return False, "conflict"
    historical = bool(history) and entry(history[0], 1, "settle")
    if history and not historical:
        return False, "conflict"
    if len(history) > 2 or (len(history) == 2 and not entry(history[1], 2, "compensate")):
        return historical, "conflict"
    if artifact is not None and artifact != "alpha":
        return historical, "conflict"
    if tip is not None and (type(tip) is not int or tip < len(history)):
        return historical, "conflict"
    if not historical or tip != len(history):
        return historical, "unknown"
    if len(history) == 2:
        return True, "reversed"
    return True, "unknown" if artifact is None else "active"
