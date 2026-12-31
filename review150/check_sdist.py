"""Check an explicitly supplied local source archive without extracting it."""

import sys
import tarfile
from pathlib import Path


def check(path):
    required = {
        "pyproject.toml",
        "LICENSE",
        "requirements-comparison.txt",
        "docs/61-comparison.md",
        "flowroom-handbook.html",
        "flowroom/py.typed",
        "flowroom/studio.html",
    }
    for folder in ("flowroom", "comparison", "tests"):
        required.update(str(p) for p in Path(folder).rglob("*.py"))
    required.add("comparison/sqlite.jsonl")
    with tarfile.open(path) as archive:
        files = {item.name.partition("/")[2]: item for item in archive if item.isfile()}
        if missing := required - files.keys():
            raise ValueError(f"Missing files {sorted(missing)}")
        for name in sorted(required):
            if archive.extractfile(files[name]).read() != Path(name).read_bytes():
                raise ValueError(f"Content mismatch {name}")
        print(len(required), "required files match")


if __name__ == "__main__":
    check(sys.argv[1])
