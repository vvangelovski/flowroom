"""Fresh, serial processes. Run from a trusted checkout, repository root."""

import argparse
import os
import subprocess
import sys
from pathlib import Path

CORE = (
    "selfcheck",
    "approval",
    "deadlines",
    "authority",
    "delivery",
    "migration",
    "audit",
    "prefix",
    "rosters",
    "claims",
    "resource",
    "interactions",
    "enterprise",
    "boundaries",
    "scope",
    "fleet",
    "queue",
)
OPTIONAL = ("parity", "upgrade_policy", "transaction", "rollback")


def replay(module):
    cmd = [sys.executable, "-B"]
    if module in CORE:
        cmd.append("-S")
    cmd += ["-m", "deep." + module]
    results = []
    for seed in ("11", "37"):
        print(module, seed, file=sys.stderr, flush=True)
        run = subprocess.run(
            cmd, capture_output=True, text=True, env={**os.environ, "PYTHONHASHSEED": seed}
        )
        if run.returncode:
            raise SystemExit(run.stdout + run.stderr)
        if run.stderr:
            print(run.stderr, file=sys.stderr)
        results.append(run.stdout)
    if results[0] != results[1]:
        raise SystemExit(f"Non-repeatable output {module}: {results!r}")
    return results[0]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--optional", action="store_true")
    parser.add_argument(
        "--capture",
        action="store_true",
        help="Emit new observations without comparing frozen evidence",
    )
    args = parser.parse_args()
    for group in (("core", CORE), ("optional", OPTIONAL)):
        label, modules = group
        if label == "optional" and not args.optional:
            continue
        observed = "".join(replay(module) for module in modules)
        print(observed, end="")
        if not args.capture and observed != Path("deep", label + ".txt").read_text():
            raise SystemExit(f"Mismatch against {label} evidence")


if __name__ == "__main__":
    main()
