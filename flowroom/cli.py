"""CLI and loopback editor. The editor runs pure transitions only."""

import argparse
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from .bpmn import export_bpmn, load_bpmn
from .graph import Flow, require
from .inspectors import describe, inspect_model
from .samples import example
from .store import Store


def simulate(payload):
    f = Flow.load(payload["flow"])
    s = f.start(**({"now": payload.get("now", 0)} | payload["facts"]))
    trace = [s.data]
    require(len(payload["steps"]) <= 200, "Use at most 200 commands")
    for cmd in payload["steps"]:
        s = f.apply(s, **cmd)
        trace.append(s.data)
    return trace


def comparison(before, after):
    old = Flow.load(before["flow"])
    new = Flow.load(after)
    a, b = old.document["nodes"], new.document["nodes"]
    state = simulate(before)[-1]
    result: dict = {"changed": sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))}
    result["stages"] = [
        {"path": k, "before": a.get(k), "after": b.get(k)} for k in result["changed"]
    ]
    try:
        revised = simulate(before | {"flow": after})[-1]
        result["pending"] = [list(state["active"]), list(revised["active"])]
    except (ValueError, KeyError) as e:
        result["replay_error"] = str(e)
    from .graph import Snapshot, dump

    try:
        result["migration"] = old.upgrade_to(new).preview(
            Snapshot(dump(state)), now=state["clock"]
        )
    except ValueError as e:
        result["migration_blocked"] = str(e)
    return result


def audit(payload):
    from dataclasses import asdict

    from .analysis import analyze

    return asdict(
        analyze(
            Flow.load(payload["flow"]),
            cases=[payload.get("facts", {})],
            required=payload.get("required", ()),
            limit=500,
            depth=32,
            now=payload.get("now", 0),
        )
    )


class Handler(BaseHTTPRequestHandler):
    database: Path | None = None

    def reply(self, body, mime="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'",
        )
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

    def do_GET(self):
        if self.headers.get("Host") != "127.0.0.1:8820":
            return self.send_error(403)
        if self.path == "/":
            self.reply(Path(__file__).with_name("studio.html").read_bytes(), "text/html")
        elif self.path == "/ops" and self.database:
            from time import time

            from .operations import read_only

            self.reply(read_only(self.database, now=int(time())))
        elif self.path in ("/maintenance", "/procurement"):
            self.reply(example(self.path[1:]).document)
        else:
            self.send_error(404)

    def do_POST(self):
        if (
            self.headers.get("Host") != "127.0.0.1:8820"
            or self.path not in ("/run", "/verify", "/audit", "/bpmn", "/import", "/compare")
            or self.headers.get("Origin") != "http://127.0.0.1:8820"
            or self.headers.get("Content-Type") != "application/json"
        ):
            return self.send_error(403)
        try:
            n = int(self.headers["Content-Length"])
            require(0 < n <= 65536, "Use at most 64 KiB")
            payload = json.loads(self.rfile.read(n))
            if self.path == "/verify":
                self.reply(inspect_model(payload))
            elif self.path == "/audit":
                self.reply(audit(payload))
            elif self.path == "/compare":
                self.reply(comparison(payload["before"], payload["after"]))
            elif self.path == "/bpmn":
                self.reply({"xml": export_bpmn(Flow.load(payload))})
            elif self.path == "/import":
                self.reply(load_bpmn(payload["xml"]).document)
            else:
                self.reply({"trace": simulate(payload)})
        except (
            KeyError,
            ValueError,
            TypeError,
            AttributeError,
            RecursionError,
            OverflowError,
        ) as e:
            self.reply({"error": str(e)})


def main(args=None):
    parser = argparse.ArgumentParser(prog="flowroom")
    cmds = parser.add_subparsers(dest="cmd", required=True)
    diff = cmds.add_parser("diff", help="Suggest stage mappings between two versions")
    diff.add_argument("source", type=Path)
    diff.add_argument("target", type=Path)
    cmds.add_parser("studio").add_argument("--database", type=Path)
    cmds.add_parser("audit").add_argument("path", type=Path)
    for name in ("describe", "verify", "shell"):
        cmds.add_parser(name).add_argument("path", type=Path)
    ops = cmds.add_parser("ops")
    ops.add_argument("path", type=Path)
    ops.add_argument("now", type=int)
    cmds.add_parser("init").add_argument("domain", choices=("maintenance", "procurement"))
    for k in (
        "export-bpmn",
        "import-bpmn",
        "metrics",
        "trace",
        "check",
        "simulate",
        "history",
        "replay",
        "inbox",
        "tick",
    ):
        p = cmds.add_parser(k)
        p.add_argument("path", type=Path)
        if k not in ("check", "simulate", "export-bpmn", "import-bpmn"):
            p.add_argument("value")
    o = parser.parse_args(args)
    try:
        if o.cmd == "studio":
            Handler.database = o.database
            print("Open http://127.0.0.1:8820/")
            with HTTPServer(("127.0.0.1", 8820), Handler) as server:
                server.serve_forever()
            return 0
        if o.cmd == "init":
            result = example(o.domain).document
        elif o.cmd == "diff":
            old, new = (
                Flow.load(json.loads(p.read_text(encoding="utf8")))
                for p in (o.source, o.target)
            )
            plan = old.upgrade_to(new)
            a, b = old.document["nodes"], new.document["nodes"]
            result = {
                "added": sorted(b.keys() - a.keys()),
                "removed": sorted(a.keys() - b.keys()),
                "changed": sorted(k for k in a.keys() & b.keys() if a[k] != b[k]),
                "suggestions": plan.suggestions(),
            }
        elif o.cmd in ("verify", "describe", "shell"):
            doc = json.loads(o.path.read_text())
            if o.cmd == "verify":
                result = inspect_model(doc)
                print(json.dumps(result, indent=2))
                return int(any(v["status"] != "proven" for v in result["results"]))
            if o.cmd == "describe":
                print(describe(Flow.load(doc)))
                return 0
            trace = simulate(doc)
            print(json.dumps(trace[-1]))
            for line in sys.stdin:
                if line.strip() == "quit":
                    break
                if line.strip() == "undo":
                    doc["steps"] = doc["steps"][:-1]
                else:
                    try:
                        candidate = doc | {"steps": [*doc["steps"], json.loads(line)]}
                        simulate(candidate)
                        doc = candidate
                    except (ValueError, KeyError, TypeError) as exc:
                        print(json.dumps({"error": str(exc)}))
                        continue
                print(json.dumps(simulate(doc)[-1]))
            return 0
        elif o.cmd == "ops":
            from .operations import read_only

            result = read_only(o.path, now=o.now)
        elif o.cmd == "audit":
            result = audit(json.loads(o.path.read_text()))
        elif o.cmd == "export-bpmn":
            print(export_bpmn(Flow.load(json.loads(o.path.read_text(encoding="utf8")))))
            return 0
        elif o.cmd == "import-bpmn":
            result = load_bpmn(o.path.read_text(encoding="utf8")).document
        elif o.cmd in ("check", "simulate"):
            doc = json.loads(o.path.read_text(encoding="utf8"))
            result = simulate(doc) if o.cmd == "simulate" else dict(Flow.load(doc).topology)
        else:
            require(o.path.is_file(), "Expected an existing Flowroom store")
            with Store(o.path) as db:
                if o.cmd == "metrics":
                    result = db.metrics(int(o.value))
                elif o.cmd == "trace":
                    result = db.trace(o.value)
                elif o.cmd == "history":
                    result = [(k, c, s.data) for k, c, s in db.history(o.value)]
                elif o.cmd == "replay":
                    result = db.replay(o.value).data
                elif o.cmd == "inbox":
                    result = db.inbox(o.value)
                else:
                    result = db.sweep(int(o.value))
        print(json.dumps(result, indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, AttributeError, RecursionError) as e:
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        return 2
