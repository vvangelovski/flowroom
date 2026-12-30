import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory

from flowroom import Store
from flowroom.cli import main
from flowroom.planner import PreviewBatch
from flowroom.samples import example


class Tests(unittest.TestCase):
    def test_cli(self):
        with (
            TemporaryDirectory() as root,
            redirect_stdout(io.StringIO()) as output,
            redirect_stderr(io.StringIO()),
        ):
            self.assertEqual(main(["init", "maintenance"]), 0)
            f = Path(root) / "policy.json"
            f.write_text(output.getvalue())
            self.assertEqual(main(["check", str(f)]), 0)
            f.write_text(
                json.dumps(
                    {
                        "flow": example().document,
                        "facts": {"high": True},
                        "steps": [{"action": "tick", "now": 86400}],
                    }
                )
            )
            self.assertEqual(main(["simulate", str(f)]), 0)
            self.assertEqual(main(["check", str(f)]), 2)
            d = Path(root) / "test.db"
            with Store(d) as db:
                db.start("a", example(), high=True)
            for action, arg in [
                ("history", "a"),
                ("inbox", "audit"),
                ("tick", "86400"),
                ("replay", "a"),
            ]:
                self.assertEqual(main([action, str(d), arg]), 0)

    def test_memo(self):
        class Rules:
            @staticmethod
            def definition(domain, v):
                return {"version": v}

            @staticmethod
            def decide(domain, p, facts):
                return {"facts": facts, "route": "a"}

            @staticmethod
            def roles(doc, route):
                return [route]

        from types import SimpleNamespace

        r = SimpleNamespace(
            pk=1,
            revision=1,
            domain="x",
            state="pending",
            votes={},
            definition={"version": 1},
            policy=1,
            decision=Rules.decide("x", 1, {"n": 1}),
        )
        b = PreviewBatch(Rules)
        b.preview(r, workflow=2, policy=1)["decision"]["facts"]["n"] = 99
        self.assertEqual(b.preview(r, workflow=2, policy=1)["decision"]["facts"]["n"], 1)
        r.decision["route"] = "b"
        self.assertRaises(ValueError, b.preview, r, workflow=2, policy=1)
        for i in range(100):
            b.decide("x", 1, {"n": i})
        self.assertFalse(b.enabled)
        self.assertEqual(b.definition("x", 1), {"version": 1})
        self.assertRaises(ValueError, b.preview, r, workflow=1, policy=1)
        cached = PreviewBatch(Rules)
        for _ in range(70):
            cached.decide("x", 1, {})
        self.assertTrue(cached.enabled)
        self.assertRaises(ValueError, PreviewBatch, Rules, size=-1)
