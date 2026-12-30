"""Run fresh isolated qualification attempts. Never aggregate partial time."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def run(label, seconds, attempts):
    with tempfile.TemporaryDirectory(dir=".") as tmp:
        base = Path(tmp)
        shutil.copytree(
            "flowroom", base / "flowroom", ignore=shutil.ignore_patterns("__pycache__")
        )
        for source in ("cluster.py", "soak.py"):
            shutil.copy(source, base)
        journal = Path(
            "qualification-journal.json"
            if label == "qualification"
            else ("smoke-journal.json" if label == "smoke" else "endurance.json")
        )
        out = Path(label + ".json")
        if journal.exists():
            shutil.copy(journal, base / "endurance.json")
        if out.exists():
            raise FileExistsError(f"Use a fresh copy without {out} to avoid stale results")
        for attempt in range(attempts):
            with subprocess.Popen(
                [sys.executable, "cluster.py", "soak", str(seconds)], cwd=base
            ) as child:
                while True:
                    src = base / "endurance.json"
                    if src.is_file():
                        data = src.read_bytes()
                        json.loads(data)
                        temp = journal.with_suffix(".tmp")
                        temp.write_bytes(data)
                        temp.replace(journal)
                    if child.poll() is not None:
                        break
                    time.sleep(5)
                if not child.returncode:
                    shutil.copy(base / "endurance.json", journal)
                    result = json.loads((base / "soak.json").read_text())
                    last = json.loads(journal.read_text())[-1]
                    assert (
                        last["reconciled"]
                        and last["elapsed"] >= seconds
                        and last["completed"] == result["completed"]
                    )
                    shutil.copy(base / "soak.json", out)
                    return
                print("Interrupted attempt", attempt + 1, flush=True)
        raise RuntimeError("No uninterrupted run completed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("profile", choices=["qualification", "soak", "smoke"])
    parser.add_argument("--attempts", type=int, default=1)
    options = parser.parse_args()
    assert __debug__ and 1 <= options.attempts <= 5
    run(
        options.profile,
        {"qualification": 14400, "soak": 43200, "smoke": 2}[options.profile],
        options.attempts,
    )
