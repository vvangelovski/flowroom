"""JSON scenarios in, machine-readable findings or a Markdown reference out."""

from dataclasses import asdict

from .graph import Flow, edges
from .verification import (
    always_requires,
    compensation_is_complete,
    deadlines_are_reachable,
    eventually_completes,
)


def inspect_model(doc):
    flow = Flow.load(doc.get("flow", doc))
    properties = [always_requires(p) for p in doc.get("required", ())]
    properties.extend(
        [compensation_is_complete(), deadlines_are_reachable(), eventually_completes()]
    )
    report = flow.verify(
        properties,
        cases=[doc["facts"]] if "facts" in doc else None,
        now=doc.get("now", 0),
        limit=1000,
    )
    result = asdict(report)
    result["tests"] = [v.pytest() for v in report.results if v.scenario is not None]
    return result


def describe(flow):
    lines = [
        f"# {flow.name} v{flow.version}",
        "",
        f"Starts at `{flow.start_at}`.",
        "",
        "| Path | Kind | Seats or handler | Destinations |",
        "|---|---|---|---|",
    ]
    for path, (_, n) in sorted(flow._nodes.items()):
        detail = ", ".join(n.get("seats", ())) or n.get("name", n.get("event", ""))
        targets = ", ".join(edges(n))
        lines.append(f"| `{path}` | {n['kind']} | {detail} | {targets} |")
    return "\n".join(lines)
