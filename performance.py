"""Ordered graph creation, inbox scale and migration input diversity."""

import json
import statistics
import sys
from pathlib import Path
from time import perf_counter
from types import SimpleNamespace

from flowroom import Store
from flowroom.planner import PreviewBatch, preview
from flowroom.samples import example


class Rules:
    @staticmethod
    def definition(domain, v):
        return {"version": v}

    @staticmethod
    def decide(domain, p, facts):
        return {"facts": facts, "route": "review" if facts["value"] >= p else "routine"}

    @staticmethod
    def roles(doc, route):
        return [route]


def measure(f, expected):
    samples = []
    for _ in range(6):
        start = perf_counter()
        value = f()
        elapsed = perf_counter() - start
        assert value == expected
        samples.append(elapsed)
    return {"seconds": statistics.median(samples[1:]), "samples": samples[1:]}


def run(domain):
    flow = example(domain)
    records = [{"high": bool(i % 2), "id": i} for i in range(10000)]
    expected = [flow.start(**x) for x in records]
    result = {}
    for w in (1, 2):
        result[f"workers{w}"] = measure(
            lambda w=w: list(flow.begin_many(records, workers=w)), expected
        )
    if sys.version_info.minor == 12:
        for unique in (4, 10000):
            rows = [
                SimpleNamespace(
                    domain=domain,
                    definition={"version": 1},
                    pk=i,
                    revision=1,
                    policy=1,
                    state="pending",
                    votes={},
                    decision=Rules.decide(domain, 1, {"value": i % unique}),
                )
                for i in range(10000)
            ]

            def project(cached, rows=rows):
                app = PreviewBatch(Rules) if cached else Rules
                return [preview(r, app) for r in rows]

            truth = project(False)
            result[str(unique)] = {
                name: measure(lambda cached=cached, project=project: project(cached), truth)
                for name, cached in [("regular", False), ("cached", True)]
            }
        with Store() as db:
            for i in range(3000):
                db.start(str(i), flow, high=True)
            seat = "safety" if domain == "maintenance" else "finance"
            page = db.inbox(seat, limit=50)
            assert len(page) == 50
            result["inbox"] = measure(lambda: db.inbox(seat, limit=50), page)
            result["plan"] = db.db.execute(
                "explain query plan SELECT run,path,due FROM seats WHERE seat=? ORDER BY due,run,path LIMIT 50",
                (seat,),
            ).fetchall()
    return result


if __name__ == "__main__":
    assert __debug__
    gil = getattr(sys, "_is_gil_enabled", lambda: True)()
    out = {d: run(d) for d in ("maintenance", "procurement")}
    out.update(version=sys.version, gil=gil)
    Path(f"perf-{sys.version_info.minor}{'' if gil else 't'}.json").write_text(
        json.dumps(out, indent=2)
    )
