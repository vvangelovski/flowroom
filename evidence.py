"""Verify the captured standalone measurements without rerunning destructive drills."""

import json
from math import ceil
from pathlib import Path
from statistics import mean, median


def read(name):
    return json.loads(Path(name + ".json").read_text())


def scores(name):
    output = {}
    for domain, versions in read(name).items():
        table = output[domain] = {}
        assert set(versions) == {"M30", "M55", "M60", "compact"}
        for engine, runs in versions.items():
            assert len(runs) == 12 and all(len(r["ms"]) == 100 for r in runs)
            values = sorted(v for r in runs for v in r["ms"])
            assert values[0] > 0
            table[engine] = {
                "round_ms": median(mean(r["ms"]) for r in runs),
                "p50": median(values),
                "p95": values[ceil(0.95 * len(values)) - 1],
                "p99": values[ceil(0.99 * len(values)) - 1],
                "wal_bytes": median(x["wal_bytes"] / 100 for x in runs),
            }
        for prior in ("M30", "M55"):
            differences = [
                mean(y["ms"]) - mean(x["ms"])
                for x, y in zip(versions["M60"], versions[prior], strict=True)
            ]
            table["M60"]["wins_vs_" + prior] = sum(i > 0 for i in differences)

    return output


def verify():
    assert __debug__
    for domain in ("maintenance", "procurement"):
        race = read("race")[domain]
        assert race["speedup"] == median(race["times"]["single"]) / median(
            race["times"]["bulk"]
        )
        for n in (1, 4, 8, 16, 32, 64):
            row = race["workers"][str(n)]
            assert row["attempts"] == row["winners"] * n
            assert row["winners"] == (100 if n == 1 else 84)
        rollout = read("rollout")[domain]
        assert rollout["cases"] == 500000 and rollout["receipts"] == 1000000
        assert rollout["rollbacks"] == 1 and rollout["reopens"] == 4
        history = read("history")[domain]
        assert (
            history["plan"]["after"]
            == history["result"]["history_bytes"]
            < history["plan"]["before"]
        )
        assert history["result"]["events"] == 1001
        assert read("scale")[domain]["cases"] == 100000
        assert read("faults")[domain] == dict.fromkeys(
            [
                "rollback",
                "ambiguous_commit",
                "poison",
                "lease_expiry",
                "compensate",
                "stale_rejected",
            ],
            10000,
        )
        checks = read("postgres")[domain]
        assert checks["vote_races"] == 20 and checks["reclaimed"] and checks["crash_rollback"]
        assert sum(checks["completed_by_worker"]) == 100
        assert read("operations")[domain] == {
            "delivered": 40,
            "rollback": True,
            "upgrade": True,
        }
        rows = read("shared")[domain]
        assert len({(r["rounds"], r["width"], r["sign"]) for r in rows}) == len(rows) == 252
        for row in rows:
            w, d = row["width"], row["rounds"]
            shape = [w] * d if w**d <= 3125 else [w] + [1] * (d - 2) + [w]
            assert list(map(len, row["trace"])) == shape + ([1] if row["sign"] else [])
            assert all(len(row["samples_us"][k]) == 8 for k in ("flowroom", "spiff"))
    assert len(read("bpmn")) == 4
    for version in ("12", "13", "14", "15", "15t"):
        data = read("perf-" + version)
        assert data["gil"] == (version != "15t")
    assert sum(read("compatibility").values()) == 240
    volume = read("volume")
    assert volume["runs"] == 2000000 and volume["events"] == 20000000
    faults = read("faults")["metrics"]
    assert (
        faults["events"] == 800000
        and faults["status_completed"] == 80000
        and faults["status_cancelled"] == 20000
    )
    assert read("restore")["suppressed_redeliveries"] == 2
    replica = read("replication")
    assert replica["caught_up"] and replica["replay"] and replica["lost_connection_rollback"]
    assert replica["tcp_disconnect_rollback"]
    mutants = read("mutations")
    assert len(mutants) == 300 and all(row["detected"] for row in mutants)
    health = read("resilience")
    assert sorted(health["deadlock_attempts"]) == [1, 2] and health["capacity"] > 0
    for domain in ["maintenance", "procurement"]:
        assert health[domain] == dict.fromkeys(["clock_regression", "corrupt", "missing"], True)
    print(json.dumps(scores("paired"), indent=2))
    import sys

    for name, limit in (("qualification", 14400), ("soak", 43200)):
        if not Path(name + ".json").exists():
            assert "--partial" in sys.argv, (
                f"Missing {name}. Pass --partial for a preliminary check."
            )
            print("INCOMPLETE", name)
            continue
        record = read(name)
        assert record["elapsed_seconds"] >= limit and record["completed"] >= int(limit * 3.4)
        assert len(record["peak_kib"]) == record["completed"] // 100
        journal = read("endurance" if name == "soak" else "qualification-journal")
        assert any(
            s["reconciled"] and s["completed"] == record["completed"] and s["elapsed"] >= limit
            for s in journal
        )
        print("Verified", name, record["completed"])


if __name__ == "__main__":
    verify()
