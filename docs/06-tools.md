# Studio, CLI and performance

## Simulate a delayed procurement decision

Start `python -m flowroom studio` and open http://127.0.0.1:8820/. Use only local trusted examples. The server has no login. Changes disappear on reload.

1. Choose Procurement. Leave high set to true. Select Advance to 86400 s. The panel expires into supervisor review.
2. Vote as Supervisor. The panel reopens with a new token. Choose any two distinct reviewers. Sign as Buyer.
3. Claim the reservation and choose fail. The next claim moves simulated time forward. Acknowledge it and choose confirmed false to investigate.
4. Select an earlier entry in the trace to truncate the remaining commands and try another route. Export the scenario to retain it.
5. Select a node and edit a target in the dropdown. Apply and restart validates every route. Use Scenario JSON for adding nodes, full definitions and nested branches.

The map shows top-level nodes. Inspect the snapshot for nested paths. Buttons simulate individual seats, external handlers and callbacks. They grant no real permissions.

## Replay an exported scenario

```python
from flowroom.cli import simulate
from flowroom.samples import example

scenario = {
    "flow": example("procurement").document,
    "facts": {"high": True},
    "steps": [{"action": "tick", "now": 86400}],
}
trace = simulate(scenario)
assert list(trace[-1]["active"]) == ["escalate"]
```

Run these commands in a fresh directory after installation. The scenario path refers to your Studio download.

```sh
flowroom init procurement > order.json
flowroom check order.json
flowroom simulate scenario.json
```

Check emits the static successor mapping. Nested graphs have fully qualified keys. A parallel parent's listed successor is its continuation after joining. Simulate returns snapshots starting with the initial state. It accepts up to 200 commands. The local editor accepts requests up to 64 KiB.

| Existing store command | What happens |
|---|---|
| flowroom inbox cases.db finance | Lists current seat assignments |
| flowroom history cases.db PO-42 | Displays commands and results. Treat output as sensitive |
| flowroom replay cases.db PO-42 | Recomputes the selected run without sending effects |
| flowroom tick cases.db 86500 | Writes eligible timer transitions using UTC seconds |

Open a valid Flowroom database only. Store initialization can create missing tables. Input validation errors produce diagnostics and exit code two. Unexpected system and database errors can propagate.

## Choose a Python runtime

```python
from flowroom import Flow

flow = Flow.load(scenario["flow"])
rows = [{"high": bool(i % 2)} for i in range(10)]
serial = list(flow.begin_many(rows))
threaded = list(flow.begin_many(rows, workers=2, chunk_size=3))
assert serial == threaded
assert serial[0].pending == ("routine",)
assert serial[1].pending == ("panel",)
```

Python 3.12 is the minimum. On interpreters exposing native sentinel and frozendict, the engine uses them for missing input identity and immutable indexes. The fallback uses an object sentinel and a read-only mapping proxy. Use mapping operations on topology in either case.

Serial execution is the default. Thread workers handle independent in-memory starts in bounded chunks and preserve input order. Benchmark the free-threaded build on your own data before enabling multiple workers. Never share a Store connection between threads. Use separate processes or threads with one connection each for durable work.

## Measure before adopting

Run `python -S performance.py` in a clean copy of the source. It writes version-specific JSON. Warmup is excluded. Every timed output is checked against a serial reference. Compare identical hardware, facts and interpreter builds. The script measures graph starts, a simple synthetic registry and a local inbox. The separate lab report shows PostgreSQL migration and end-to-end workloads.
