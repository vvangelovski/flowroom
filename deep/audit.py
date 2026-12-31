"""Reconcile the frozen ledger by a line scanner, independent of its regex."""

import csv
from pathlib import Path

from .check import compare, mutant, record


def scan():
    for path in [*sorted(Path().glob("*.md")), *sorted(Path("docs").glob("*.md"))]:
        fence = None
        line_start = 0
        language = ""
        code: list[str] = []
        for line_no, line in enumerate(path.read_text().splitlines(), 1):
            if fence:
                if line.strip() == fence:
                    yield str(path), line_start, language, "\n".join(code)
                    fence = None
                else:
                    code.append(line)
            elif line.startswith(("```", "~~~")):
                fence = line[:3]
                line_start = line_no
                language = line[3:].strip()
                code = []
        compare(fence, None)


def main():
    blocks = list(scan())
    with open("review150/examples.tsv") as file:
        ledger = [
            (r["source"], int(r["line"]), r["format"])
            for r in csv.DictReader(file, delimiter="\t")
            if r["format"] != "inline"
        ]
    actual = sorted(row[:3] for row in blocks)
    compare(actual, sorted(ledger))
    mutant(actual, sorted(ledger[1:]))
    for chapter, count in [("06", 1), ("32", 2), ("43", 7)]:
        code = [
            body
            for p, _, kind, body in blocks
            if p.startswith("docs/" + chapter + "-") and kind == "python"
        ][:count]
        compare(len(code), count)
        scope = {}
        exec("\n".join(code), scope)
        if chapter == "06":
            compare(list(scope["trace"][-1]["active"]), ["escalate"])
        if chapter == "32":
            compare(scope["accepted"], {("letter-1", 1)})
            scope["db"].close()
        if chapter == "43":
            compare(scope["again"]["token"], scope["job"]["token"])
            compare(len(scope["provider"]), 1)
    record("inventory", actual)


if __name__ == "__main__":
    main()
