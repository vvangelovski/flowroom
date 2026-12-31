"""Portable checks. No optional library imports."""

import json
from pathlib import Path
from unittest import TestCase

from .verify import check, evaluate, vector


class Projection(TestCase):
    def test_examples(self) -> None:
        data = Path(__file__).with_name("export.json").read_bytes()
        check(data)
        rows = json.loads(data)
        check(json.dumps(rows[::-1]).encode())
        for mutant in [
            rows[:-1],
            rows + [rows[0]],
            [rows[0] | {"other": 1}, *rows[1:]],
            [rows[0] | {"verdict": "verified"}, *rows[1:]],
        ]:
            with self.assertRaises(ValueError):
                check(json.dumps(mutant).encode())
        with self.assertRaises(ValueError):
            check(data.replace(b'"v": 1', b'"v": 1, "v": 1', 1))
        with self.assertRaises(ValueError):
            check(data.replace(b'"revision": 1', b'"revision": true', 1))

    def test_unknowns(self) -> None:
        a = vector("r1")
        for changed in [
            a | {"size": 5.0},
            a | {"fence": True},
            a | {"actor": "A"},
            a | {"op": "r2"},
        ]:
            self.assertEqual(evaluate(a, changed, a, True), "quarantine")
            self.assertEqual(evaluate(changed, changed, changed, True), "quarantine")
        self.assertEqual(evaluate(a, None, a, False), "quarantine")
        self.assertEqual(evaluate(a, a, a, 1), "quarantine")
