"""Regenerate the handbook API index or detect drift, without optional imports."""

import ast
import sys
from pathlib import Path

PACKAGE = Path("flowroom")


def index():
    yield "# Public API index\n"
    yield "Generated from the supplied Python source. Run `python -S reference.py --check` to detect drift. Data classes list public input fields. Inherited methods appear on the base class. Internal helpers are omitted.\n"
    exports = {}
    for node in ast.parse((PACKAGE / "__init__.py").read_text()).body:
        if isinstance(node, ast.ImportFrom):
            exports.setdefault(node.module, set()).update(n.name for n in node.names)
    exports.update(
        {
            "asyncio": {"AsyncStore"},
            "bpmn": {"export_bpmn", "load_bpmn"},
            "pipeline": {"Pipeline", "parallel_bulk", "bulk"},
            "storage": {"archive", "restore", "expand_history", "Compaction", "Footprint"},
            "operations": {"dashboard", "observe", "read_only"},
            "notation": {"waypoints", "diagram", "layout", "compatibility"},
            "history": {"Sandbox", "Case"},
            "worker": {"work_once", "serve"},
            "rollout": {"Progress", "Rollout"},
            "inspectors": {"describe", "inspect_model"},
            "model_flow": {"Workflow", "Approval", "Action", "ModelCase", "approval", "action"},
            "django": {"DjangoWorkflow", "desk_urls", "inbox", "send", "start"},
            "cli": {"audit", "simulate", "comparison", "main"},
        }
    )
    for mod, names in {
        "dispatch": ["pool"],
        "verification": ["Property", "Verification", "Verdict"],
        "analysis": ["Analysis", "Finding", "capacity"],
        "testing": ["Report", "explore"],
        "ports": ["Delivery", "Sink"],
    }.items():
        exports[mod].update(names)
    for module, names in sorted(exports.items()):
        yield f"## flowroom.{module}\n"
        yield "```text"
        tree = ast.parse((PACKAGE / f"{module}.py").read_text())

        def signature(node):
            prefix = "async " if isinstance(node, ast.AsyncFunctionDef) else ""
            args = ast.unparse(node.args)
            result = " -> " + ast.unparse(node.returns) if node.returns else ""
            return prefix + node.name + "(" + args + ")" + result

        for item in tree.body:
            if isinstance(item, ast.TypeAlias) and ast.unparse(item.name) in names:
                yield ast.unparse(item)
            if getattr(item, "name", None) not in names:
                continue
            if isinstance(item, ast.FunctionDef):
                yield signature(item)
            if isinstance(item, ast.ClassDef):
                yield "class " + item.name
                for method in item.body:
                    if (
                        isinstance(method, ast.AnnAssign)
                        and not ast.unparse(method.target).startswith("_")
                        and "init=False" not in ast.unparse(method)
                    ):
                        yield "    " + ast.unparse(method)
                    if isinstance(method, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                        method.name == "__init__" or not method.name.startswith("_")
                    ):
                        yield "    " + signature(method)
        yield "```\n"


if __name__ == "__main__":
    path = Path("docs/20-api.md")
    result = "\n".join(index())
    if "--check" in sys.argv:
        if result != path.read_text():
            raise SystemExit("Regenerate the public API index with python -S reference.py")
    else:
        path.write_text(result)
