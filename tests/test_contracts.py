import unittest
from dataclasses import dataclass
from enum import StrEnum
from http.client import HTTPConnection
from http.server import HTTPServer
from threading import Thread

from flowroom import Workflow, all_of, compare, everyone, first, quorum
from flowroom.cli import Handler
from flowroom.stages import Sequence, advance


class Risk(StrEnum):
    LOW = "low"


@dataclass
class Local:
    route: Risk

    def explain(self):
        return self.route.value


class Router:
    routes = Risk

    def decide(self, facts):
        return Local(facts)


class Original(Workflow[Risk, Risk]):
    version = 1
    approvals = {Risk.LOW: all_of("safety", "quality")}
    policy = Router()


class Revised(Original):
    version = 2
    approvals = {Risk.LOW: all_of("safety", "manager")}


class Contracts(unittest.TestCase):
    def test_legacy(self):
        self.assertIn("safety", Original.plan(Risk.LOW).explain())
        self.assertEqual(Revised.snapshot()["version"], 2)
        result = compare(Original, Revised, Risk.LOW, votes={"quality": "Kim"})
        self.assertEqual(result.added, ("manager",))
        self.assertEqual(result.removed, ("quality",))
        self.assertIn("Kim", result.explain())
        self.assertRaises(ValueError, compare, Revised, Original, Risk.LOW)
        self.assertRaises(
            ValueError, compare, Original, Revised, Risk.LOW, votes={"invalid": "Kim"}
        )
        self.assertRaises(TypeError, Original.required, "low")
        with self.assertRaises(ExceptionGroup):

            class Broken(Original):
                version = 0
                approvals = {"oops": ()}

    def test_stages(self):
        seq = Sequence(
            everyone("intake"), first("a", "b"), quorum(2, "a", "b", "c"), everyone("sign")
        )
        self.assertRaises(ValueError, seq.select, flagged=1)
        plan = seq.select(flagged=True)
        self.assertEqual(advance(plan, "panel", {"a"}), "panel")
        self.assertEqual(advance(plan, "panel", {"a", "b"}), "final")
        self.assertRaises(ValueError, advance, plan, "panel", {"other"})

    def test_http(self):
        class LocalHandler(Handler):
            def log_message(self, *args):
                pass

        with HTTPServer(("127.0.0.1", 0), LocalHandler) as server:
            thread = Thread(target=server.serve_forever, args=(0.02,))
            thread.start()
            try:

                def req(path, body=None, host="127.0.0.1:8820", origin="http://127.0.0.1:8820"):
                    c = HTTPConnection(*server.server_address, timeout=3)
                    try:
                        c.request(
                            "POST" if body else "GET",
                            path,
                            body,
                            {
                                "Host": host,
                                "Origin": origin,
                                "Content-Type": "application/json",
                            },
                        )
                        r = c.getresponse()
                        return r.status, r.read()
                    finally:
                        c.close()

                self.assertEqual(req("/")[0], 200)
                self.assertEqual(req("/", host="invalid")[0], 403)
                self.assertEqual(req("/other")[0], 404)
                self.assertEqual(req("/run", "{}", origin="invalid")[0], 403)
                self.assertIn(b"error", req("/run", "{}")[1])
                doc = req("/maintenance")[1].decode()
                import json
                from pathlib import Path
                from tempfile import TemporaryDirectory

                from flowroom import Store

                self.assertIn(
                    b"findings",
                    req(
                        "/audit", json.dumps({"flow": json.loads(doc), "facts": {"high": True}})
                    )[1],
                )
                self.assertIn(b"results", req("/verify", doc)[1])
                self.assertEqual(req("/ops")[0], 404)
                with TemporaryDirectory() as base:
                    LocalHandler.database = Path(base) / "file"
                    Store(LocalHandler.database).close()
                    self.assertIn(b"metrics", req("/ops")[1])
                xml = req("/bpmn", doc)[1]
                self.assertEqual(json.loads(req("/import", xml)[1]), json.loads(doc))
                self.assertIn(
                    b"changed",
                    req(
                        "/compare",
                        json.dumps(
                            {
                                "before": {
                                    "flow": json.loads(doc),
                                    "steps": [],
                                    "facts": {"high": True},
                                },
                                "after": json.loads(doc),
                            }
                        ),
                    )[1],
                )
                self.assertIn(
                    b"trace",
                    req("/run", '{"flow":' + doc + ',"facts":{"high":true},"steps":[]}')[1],
                )
            finally:
                server.shutdown()
                thread.join()
