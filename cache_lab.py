"""Measure time and incremental Python memory separately on two input distributions."""

import json
import tracemalloc
from pathlib import Path
from statistics import median
from time import perf_counter

from flowroom.samples import example


def exercise(domain, distinct, n=2000):
    model = example(domain)
    engines = [model, model.compile(), model.compile(cache_size=32)]
    names = ["direct", "compiled", "cache32"]
    facts = [{"high": bool(i % 2), "case_id": i if distinct else i % 2} for i in range(n)]
    result = {key: {"ms": []} for key in names}
    for i, e in enumerate(engines):
        for f in facts:
            assert e.start(**f) == model.start(**f)
        if i:
            e.clear()
        tracemalloc.start()
        for f in facts:
            e.start(**f)
        result[names[i]]["peak_bytes"] = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    for r in range(9):
        for k in range(3):
            i = (k + r) % 3
            start = engines[i].start
            before = perf_counter()
            for f in facts:
                start(**f)
            result[names[i]]["ms"].append((perf_counter() - before) * 1000)
    for row in result.values():
        row["median_ms"] = median(row["ms"])
    return result


if __name__ == "__main__":
    assert __debug__
    Path("cache.json").write_text(
        json.dumps(
            {
                d: {k: exercise(d, k == "unique") for k in ("repeated", "unique")}
                for d in ("maintenance", "procurement")
            },
            indent=2,
        )
    )
