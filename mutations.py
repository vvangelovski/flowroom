"""Targeted mutation check, always on temporary copies. Baseline must pass first."""

import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

changes = [
    ("graph", 'actor not in t["votes"].values()', "True"),
    ("graph", 'ready = len(t["votes"]) >=', 'ready = len(t["votes"]) >'),
    ("graph", 'and now < t.get("due", now + 1)', 'and now <= t.get("due", now + 1)'),
    ("graph", 'and args.get("lease") == t["lease"]', "and True"),
    ("graph", 'and args["token"] == t["token"]', "and False"),
    ("graph", 'and now >= s["clock"]', 'and now > s["clock"]'),
    ("graph", 'if not s["active"] and not queue:', "if True:"),
    (
        "graph",
        'if n.get("remind"):\n                    del active[k]["due"]',
        'if False:\n                    del active[k]["due"]',
    ),
    ("store", 'previous["revision"] == cmd["expected"]', "True"),
    ("store", "prior[0] == body", "True"),
    ("store", 'c["action"] == action', "True"),
    ("storage", 'n == header["revision"]', "True"),
    ("storage", "current.revision == self.revision", "False"),
    ("review", "directory.departments[v] != own", "True"),
    ("review", "not in holders", "in holders"),
    ("analysis", "required - voted", "voted - required"),
    ("deployment", "and not w.draining", "and True"),
    ("deployment", "and needed <= w.handlers", "and True"),
    ("pipeline", "if self.atomic:", "if not self.atomic:"),
    ("upgrade", 't["routes"] == n["routes"]', "True"),
]


def run(base):
    return subprocess.run(
        [sys.executable, "-BS", "-m", "unittest", "discover", "-f"],
        cwd=base,
        capture_output=True,
        text=True,
        timeout=25,
    )


def comparisons():
    """Select single comparisons in source order, capped per module."""
    import ast

    pairs = {
        ast.Eq: "!=",
        ast.NotEq: "==",
        ast.In: "not in",
        ast.NotIn: "in",
        ast.Gt: "<=",
        ast.Lt: ">=",
        ast.LtE: ">",
        ast.GtE: "<",
        ast.Is: "is not",
        ast.IsNot: "is",
    }
    for module in (
        "design",
        "planner",
        "api",
        "stages",
        "ports",
        "deployment",
        "pipeline",
        "bpmn",
        "notation",
        "verification",
        "rollout",
        "history",
        "fleet",
        "store",
        "analysis",
        "graph",
        "storage",
        "upgrade",
        "testing",
        "access",
        "graph",
        "dispatch",
        "people",
        "operations",
        "review",
    ):
        src = Path("flowroom", module + ".py").read_text()
        count = 0
        for node in sorted(
            (n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Compare)),
            key=lambda n: n.lineno,
        ):
            if len(node.ops) != 1 or node.lineno != node.end_lineno:
                continue
            expr = ast.get_source_segment(src, node)
            if src.count(expr) != 1 or expr.startswith("__name__"):
                continue
            change = (
                "("
                + ast.get_source_segment(src, node.left)
                + ")"
                + " "
                + pairs[type(node.ops[0])]
                + " "
                + "("
                + ast.get_source_segment(src, node.comparators[0])
                + ")"
            )
            row = (module, expr, change)
            if row not in changes:
                changes.append(row)
                count += 1
            if count == 19 or len(changes) >= 300:
                break
        if len(changes) >= 300:
            return


def main():
    comparisons()
    results = []
    with tempfile.TemporaryDirectory() as root:
        base = Path(root)
        for name in ("flowroom", "tests"):
            shutil.copytree(name, base / name, ignore=shutil.ignore_patterns("__pycache__"))
        clean = run(base)
        assert clean.returncode == 0, clean.stderr[-600:]
        for name, old, new in changes:
            src = Path("flowroom") / (name + ".py")
            text = src.read_text()
            assert old in text, old
            changed = text.replace(old, new, 1)
            compile(changed, str(src), "exec")
            (base / src).write_text(changed)
            try:
                r = run(base)
            except subprocess.TimeoutExpired:
                print(name, old, "timeout", flush=True)
                r = subprocess.CompletedProcess([], 1, "", "timeout")
            (base / src).write_text(text)
            match = re.search(r"(?:FAIL|ERROR): (test_\w+)", r.stderr)
            killed = bool(r.returncode and match)
            results.append(
                {
                    "file": name,
                    "before": old,
                    "after": new,
                    "detected": killed,
                    "example": match[1] if match else None,
                }
            )
            print(name, old, killed, flush=True)
    Path("mutations.json").write_text(json.dumps(results, indent=2))
    assert all(row["detected"] for row in results)


if __name__ == "__main__":
    main()
