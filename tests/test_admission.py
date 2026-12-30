from unittest import TestCase

from flowroom import Dispatch, Flow, Store, effect, end


class Admission(TestCase):
    def test_default_lane(self):
        with Store() as db:
            f = Flow("book", 1, "job", job=effect("send", "done"), done=end())
            db.start("a", f)
            self.assertEqual(Dispatch(db).claim(0)["run"], "a")


class Guardrails(TestCase):
    def test_schema(self):
        from enum import StrEnum
        from types import SimpleNamespace

        from flowroom import Workflow

        class Route(StrEnum):
            DEFAULT = "default"

        class Policy(Workflow):
            version = 1
            policy = SimpleNamespace(routes=Route)
            approvals = {Route.DEFAULT: ("a",)}

        self.assertEqual(Policy.approvals[Route.DEFAULT], ("a",))

    def test_pipeline_dispatch(self):
        from flowroom.samples import example

        with Store() as db:
            calls = []

            def capture(requests):
                calls.append(len(requests))
                return []

            db._start_many = capture
            with db.pipeline() as p:
                for run in "ab":
                    p.start(run, example(), high=True)
            self.assertEqual(calls, [2])
            with db.pipeline() as p:
                for run in "cc":
                    p.start(run, example(), high=True)
            self.assertEqual(calls, [2])

    def test_adaptive_chunks(self):
        from unittest.mock import patch

        from flowroom.samples import example

        for cost, expected in [(0.3, 1), (0.02, 4), (0.1, 2)]:
            seen = []

            def source(seen=seen):
                for i in range(10):
                    seen.append(i)
                    yield str(i), {"high": True}

            with (
                Store() as db,
                patch("flowroom.pipeline.monotonic", side_effect=[0, cost, 1, 2]),
            ):
                rows = db.bulk(example(), source(), size=2, adaptive=True)
                for _ in range(3):
                    next(rows)
                self.assertEqual(len(seen), 2 + expected)
                rows.close()

    def test_prefetch_bound(self):
        from flowroom.pipeline import parallel_bulk
        from flowroom.samples import example

        seen = []

        def source(seen=seen):
            for i in range(8):
                seen.append(i)
                yield str(i), {"high": False}

        it = parallel_bulk(Store, example(), source(), workers=2, size=1)
        next(it)
        self.assertEqual(len(seen), 4)
        it.close()

    def test_diff(self):
        import contextlib
        import io
        import json
        import tempfile
        from pathlib import Path

        from flowroom.cli import main
        from tests.test_fiftyfive import approval

        with tempfile.TemporaryDirectory() as d:
            paths = [Path(d) / name for name in ["a", "b"]]
            for path, f in zip(paths, [approval(), approval(2, "new")], strict=True):
                path.write_text(json.dumps(f.document))
            with contextlib.redirect_stdout(out := io.StringIO()):
                self.assertEqual(main(["diff", *map(str, paths)]), 0)
            self.assertEqual(json.loads(out.getvalue())["suggestions"], {"review": "new"})

    def test_checkpoint_spacing(self):
        from flowroom import choose, wait
        from flowroom.storage import encode

        f = Flow(
            "snap",
            1,
            "hold",
            hold=wait("ready", "route"),
            route=choose("ready", "done", "hold"),
            done=end(),
        )
        with Store() as db:
            db.start("run", f, ready=False, items=list(range(400)))
            for i in range(1, 7):
                db.send(
                    "run",
                    "signal",
                    key=str(i),
                    expected=i,
                    now=i,
                    event="ready",
                    path="hold",
                    value=False,
                    token=i,
                )
            rows = list(encode(db, "run", 3, 1))
            self.assertEqual(
                [rev for rev, raw, _ in rows if not raw.startswith("@")], [1, 4, 7]
            )
            self.assertTrue(rows[4][1].startswith("@4:"))
