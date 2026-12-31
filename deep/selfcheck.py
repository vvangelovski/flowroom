"""Audit the finite oracles before importing any production module."""

import ast
import sys
from pathlib import Path
from typing import get_type_hints

from . import business, effect_spec, spec
from .check import compare, mutant, record, shrink


def main():
    for name in ("business", "spec", "effect_spec", "check"):
        module = ast.parse(Path("deep", name + ".py").read_text())
        for node in ast.walk(module):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    compare(alias.name in sys.stdlib_module_names, True)
            if isinstance(node, ast.ImportFrom):
                compare(
                    node.level == 0 and node.module.split(".")[0] in sys.stdlib_module_names,
                    True,
                )
    compare(
        any(m.split(".")[0] in {"django", "flowroom", "viewflow"} for m in sys.modules), False
    )
    for cls in (business.Step, spec.Event, spec.State, effect_spec.Notice):
        hints = get_type_hints(cls)
        if not hints:
            raise AssertionError(cls)
    compare({"a": [1, True]}, {"a": [1, True]})
    mutant({"a": [1, True]}, {"a": [True, 1]})
    mutant(effect_spec.Notice(revision=True), effect_spec.Notice())
    calls = 0

    def fails(seq):
        nonlocal calls
        calls += 1
        return list(spec.model(seq)) != list(spec.model(seq, threshold=1))

    short = shrink((spec.A, spec.B, spec.S, spec.T, spec.C, spec.E), fails)
    compare(len(short), 1)
    if calls > 64 or not fails(short):
        raise AssertionError("shrink")
    record("selfcheck", [short, calls])


if __name__ == "__main__":
    main()
