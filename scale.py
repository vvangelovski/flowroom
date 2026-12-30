"""Standalone scale and migration verification. No network."""

import json
from math import ceil
from pathlib import Path
from time import perf_counter

from flowroom import Flow, Store
from flowroom.samples import example


def percentiles(values):
    return {
        str(p): round(1000 * sorted(values)[ceil(len(values) * p / 100) - 1], 4)
        for p in [50, 95, 99]
    }


def study(domain, n):
    flow = example(domain)
    target = Flow.load(flow.document | {"version": flow.version + 1})
    plan = flow.upgrade_to(target)
    with Store() as store:
        times = []
        for i in range(n):
            at = perf_counter()
            store.start(str(i), flow, high=bool(i % 2))
            times.append(perf_counter() - at)
        seat = "safety" if domain == "maintenance" else "finance"
        pages = []
        cursor = None
        count = 0
        while True:
            at = perf_counter()
            rows = store.page(seat, after=cursor, limit=500)
            pages.append(perf_counter() - at)
            if not rows:
                break
            cursor = rows[-1]
            count += len(rows)
        assert count == n
        at = perf_counter()
        assert store.metrics(0)["status_running"] == n
        metrics = perf_counter() - at
        at = perf_counter()
        good = 0
        for _, change in plan.batch(
            store, ((str(i), 1) for i in range(n)), now=1, reason="test", job="v2"
        ):
            assert (
                "conflict" not in change and not {"active", "groups", "facts"} & change.keys()
            )
            good += 1
        assert good == n
        return {
            "cases": n,
            "start_ms": percentiles(times),
            "page_ms": percentiles(pages),
            "metrics_ms": metrics * 1000,
            "preview_seconds": perf_counter() - at,
        }


if __name__ == "__main__":
    result = {}
    for domain in ("maintenance", "procurement"):
        result[domain] = study(domain, 100000)
        print(domain, result[domain], flush=True)
    Path("scale.json").write_text(json.dumps(result, indent=2))
