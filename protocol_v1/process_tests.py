"""Two contenders at most. Exit expectations are independent of coordinator internals."""

import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from flowroom import Store

from .coordinator import sql
from .export import A, B, G, finish, host


def launch(root: Path, action: str) -> subprocess.Popen[str]:
    return subprocess.Popen(
        [sys.executable, "-B", "-S", "-m", "protocol_v1.child", str(root), action],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )


def single(root: Path, action: str, code: int = 0) -> str:
    with launch(root, action) as p:
        text = p.communicate(timeout=9)[0].strip()
        assert p.returncode == code, (action, p.returncode)
        return text


def pair(root: Path, a: str, b: str) -> list[str]:
    with launch(root, "+" + a) as x, launch(root, "+" + b) as y:
        for p in (x, y):
            assert p.stdout and p.stdout.readline().strip() == "ready"
        for p in (x, y):
            assert p.stdin
            p.stdin.write("go\n")
            p.stdin.flush()
        out = [p.communicate(timeout=9)[0].strip() for p in (x, y)]
        assert x.returncode == y.returncode == 0
        return out


def inventory(root: Path) -> tuple[int, ...]:
    result = []
    for kind in ("artifact", "event"):
        with sql(root / kind) as db:
            result.append(db.execute("select count(*) from pins").fetchone()[0])
    return tuple(result)


class Processes(TestCase):
    def test_cuts(self) -> None:
        for cut, count, blocked in [
            ("anchor", 0, True),
            ("admit", 0, False),
            ("claim", 0, False),
            ("before-artifact", 0, True),
            ("mid-artifact", 0, True),
            ("artifact", 1, False),
            ("pinned", 1, False),
            ("before-event", 1, True),
            ("mid-event", 1, True),
            ("event", 2, False),
            ("logged", 2, False),
            ("checked", 2, False),
            ("settled", 2, False),
        ]:
            with self.subTest(cut=cut), TemporaryDirectory() as d:
                root = Path(d) / "db"
                h = host(root)
                h.install()
                single(root, cut, 73)
                expected = (int(count > 0), int(count > 1))
                self.assertEqual(inventory(root), expected)
                self.assertEqual(
                    h.verdict(A),
                    "quarantine"
                    if blocked
                    else ("verified" if cut == "settled" else "pending"),
                )
                for _ in range(2):
                    self.assertEqual(
                        single(root, "repair"), "blocked" if blocked else "verified"
                    )
                    self.assertEqual(inventory(root), expected if blocked else (1, 1))
                    with Store(h.flow) as db:
                        history = db.db.execute("select count(*) from events").fetchone()[0]
                        if not blocked:
                            self.assertEqual(db.replay(A.run).status, "completed")
                    if _ == 0:
                        first = history
                    else:
                        self.assertEqual(first, history)
                print(cut, "held" if blocked else "verified", flush=True)

    def test_pairs(self) -> None:
        with TemporaryDirectory() as d:
            root = Path(d) / "db"
            h = host(root)
            h.install()
            single(root, "artifact", 73)
            replies = pair(root, "repair", "repair")
            self.assertIn("verified", replies)
            self.assertEqual(inventory(root), (1, 1))
            self.assertEqual(h.verdict(A), "verified")
            results = pair(root, "beta", "gamma")
            self.assertEqual(sorted(results), ["lost", "won"])
            winner = (B, G)[results.index("won")]
            self.assertEqual(inventory(root), (1, 1))
            finish(h, winner, 7)
            for k in ("artifact", "event"):
                with sql(root / k) as db:
                    self.assertEqual(
                        db.execute("select receipt from pins order by n").fetchall(),
                        [(A.bound,), (winner.bound,)],
                    )
            self.assertEqual(h.verdict(winner), "verified")
