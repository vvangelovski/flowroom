"""Run the trusted Markdown in separate interpreters with assertions enabled."""

import argparse
import re
import subprocess
import sys
from pathlib import Path


def run(*args):
    subprocess.run(args, check=True)


def docs(full):
    count = 0
    for p in [Path("README.md"), *sorted(Path("docs").glob("*.md"))]:
        source = p.read_text()
        for path in re.findall(r"\]\(([^)]*\.md)\)", source):
            assert (p.parent / path).is_file(), path
        blocks = re.findall(r"^```python\n(.*?)^```$", source, flags=re.S | re.M)
        if p.name == "08-postgres.md":
            continue  # Executed inside the disposable cluster by pg_lab.py
        django = p.name in ("05-django.md", "54-django.md", "55-actions.md")
        if django and not full:
            continue
        if blocks:
            run(sys.executable, *(() if django else ("-S",)), "-c", "\n".join(blocks))
            count += len(blocks)
            print(p, len(blocks), flush=True)
    assert count == (353 if full else 326), count


if __name__ == "__main__":
    assert __debug__
    if Path("reference.py").exists() and sys.version_info.minor == 12:
        run(sys.executable, "-S", "reference.py", "--check")
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true")
    parser.add_argument("--docs-only", action="store_true")
    o = parser.parse_args()
    docs(o.full)
    if not o.docs_only:
        run(sys.executable, "-S", "-m", "unittest", "discover")
        if o.full:
            run("ruff", "check", ".")
            run("ruff", "format", "--check", ".")
            run(sys.executable, "django_demo.py")
            run(sys.executable, "django_checks.py")
            run(
                sys.executable,
                "-c",
                "import django_demo; django_demo.call_command('makemigrations','flowroom',check=True,dry_run=True)",
            )
