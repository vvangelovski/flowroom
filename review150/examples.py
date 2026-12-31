"""Reproduce the reviewed selection on this trusted revision only."""

import re
import subprocess
import sys
from pathlib import Path

DEFER = {
    "06": "threads",
    "08": "PostgreSQL",
    "09": "async worker",
    "22": "adaptive ingestion",
    "33": "release scale",
    "42": "thread worker",
    "25": "reconnect drill",
    "32": "delivery adapter",
    "41": "fleet",
    "43": "fencing",
}
FENCE = re.compile(r"^(`{3}|~{3})([^\n]*)\n(.*?)^\1[ \t]*$", re.M | re.S)


def main():
    if not __debug__:
        raise RuntimeError("Enable assertions")
    rows = ["source\tline\tformat\tstatus"]
    for path in [*sorted(Path(".").glob("*.md")), *sorted(Path("docs").glob("*.md"))]:
        source = path.read_text()
        chapter = path.name[:2]
        code = []
        for line_no, line in enumerate(source.splitlines(), 1):
            if re.search(r"(`(?:python(?:3.12)? |flowroom |uv |ruff )|^\| flowroom )", line):
                rows.append(f"{path}\t{line_no}\tinline\treview per command")
        for m in FENCE.finditer(source):
            kind = m[2].strip()
            status = "reference only"
            if kind == "python":
                if chapter in DEFER:
                    status = "deferred " + DEFER[chapter]
                else:
                    code.append(m[3])
                    status = "chapter passed"
            if kind in {"sh", "bash"}:
                subprocess.run(["bash", "-n"], input=m[3], text=True, check=True)
                status = "syntax only"
            rows.append(f"{path}\t{1 + source.count(chr(10), 0, m.start())}\t{kind}\t{status}")
        if code:
            print(path, len(code), flush=True)
            flags = [] if chapter in {"05", "54", "55"} else ["-S"]
            subprocess.run([sys.executable, *flags, "-c", "\n".join(code)], check=True)
    Path("review150/examples.tsv").write_text("\n".join(rows) + "\n")


if __name__ == "__main__":
    main()
