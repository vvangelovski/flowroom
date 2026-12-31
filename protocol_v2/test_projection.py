"""Expected decisions transcribed from the frozen plan, independent of generator branches."""

import json
from pathlib import Path
from unittest import TestCase

from .generate import generate, receipt
from .verify import check
from .visibility import evaluate

DATA = Path(__file__).with_name("export.json").read_bytes()
EXPECTED = {
    "live": (True, "active"),
    "undone": (True, "reversed"),
    "removed": (True, "reversed"),
    "rollback": (True, "unknown"),
    "unavailable": (True, "unknown"),
    "missing": (True, "unknown"),
    "replaced": (True, "conflict"),
    "foreign": (True, "conflict"),
    "gap": (True, "conflict"),
    "absent": (False, "unknown"),
}


class Projection(TestCase):
    def test_exact(self) -> None:
        self.assertEqual(DATA, generate())
        check(DATA)
        rows = json.loads(DATA)
        self.assertEqual({r["case"]: (r["historical"], r["current"]) for r in rows}, EXPECTED)
        check(json.dumps(rows[::-1]).encode())

    def test_forgery(self) -> None:
        for index in range(len(EXPECTED)):
            rows = json.loads(DATA)
            with self.assertRaises(ValueError):
                check(json.dumps(rows[:index] + rows[index + 1 :]).encode())
            for key in rows[index]:
                mutant = json.loads(DATA)
                del mutant[index][key]
                with self.assertRaises(ValueError):
                    check(json.dumps(mutant).encode())
            rows[index]["historical"] = not rows[index]["historical"]
            with self.assertRaises(ValueError):
                check(json.dumps(rows).encode())
        for field, value in (
            ("current", "active"),
            ("historical", 1),
            ("tip", True),
            ("extra", 0),
        ):
            rows = json.loads(DATA)
            rows[1][field] = value
            with self.assertRaises(ValueError):
                check(json.dumps(rows).encode())
        for bad in (
            DATA.ljust(65536),
            DATA.replace(b'"seq": 1', b'"seq": 2,"seq": 1', 1),
            DATA.replace(b'"revision": 1', b'"revision": 1.0', 1),
            json.dumps(json.loads(DATA) * 2).encode(),
        ):
            with self.assertRaises(ValueError):
                check(bad)

    def test_omitted_reversal(self) -> None:
        rows = json.loads(DATA)
        row = next(r for r in rows if r["case"] == "undone")
        row["history"].pop()
        for tip, verdict in [(2, "unknown"), (1, "active")]:
            row.update(tip=tip, current=verdict)
            self.assertEqual(
                evaluate(row["receipt"], row["history"], tip, "alpha"), (True, verdict)
            )
            with self.assertRaises(ValueError):
                check(json.dumps(rows).encode())

    def test_invalid_history(self) -> None:
        r = receipt()
        s = {"seq": 1, "kind": "settle", "receipt": r}
        c = {"seq": 2, "kind": "compensate", "receipt": r}
        for change in (
            {"seq": True},
            {"seq": 1.0},
            {"kind": "approve"},
            {"receipt": r | {"op": "r2"}},
            {"extra": None},
        ):
            self.assertEqual(evaluate(r, [s | change], 1, "alpha"), (False, "conflict"))
        for log in (
            [s, s],
            [s, c, c],
            [s, c, s],
            [s, c | {"receipt": r | {"revision": True}}],
            [s, c | {"seq": 2.0}],
        ):
            self.assertEqual(evaluate(r, log, len(log), "alpha"), (True, "conflict"))
        for tip in (True, 1.0, -1, 0, "1"):
            self.assertEqual(evaluate(r, [s], tip, "alpha"), (True, "conflict"))
        self.assertEqual(evaluate(r, [s, c], 2, "beta"), (True, "conflict"))
        self.assertEqual(evaluate(r, [s, c], None, None), (True, "unknown"))
        self.assertEqual(evaluate(r, [s, c], 3, "alpha"), (True, "unknown"))
        self.assertEqual(evaluate(r, [c, s], 2, None), (False, "conflict"))
