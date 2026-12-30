"""Synthetic examples shared by the CLI, designer and tests."""

from .graph import Flow, choose, effect, end, task, wait
from .stages import everyone, first, quorum


def example(domain="maintenance"):
    if domain not in ("maintenance", "procurement"):
        raise ValueError("Unknown example")
    a, b, c, last = (
        ("safety", "quality", "audit", "manager")
        if domain == "maintenance"
        else ("finance", "director", "compliance", "buyer")
    )
    return Flow(
        domain,
        1,
        "route",
        route=choose("high", "panel", "routine"),
        panel=task(quorum(2, a, b, c), "sign", timeout=86400, expired="escalate"),
        routine=task(first(a, b), "sign"),
        sign=task(everyone(last), "reserve"),
        escalate=task(everyone("supervisor"), "panel"),
        reserve=effect("reserve", "response", undo="release"),
        response=wait("confirmed", "result"),
        result=choose("confirmed", "done", "investigate"),
        investigate=task(everyone("supervisor"), "response"),
        done=end(),
    )
