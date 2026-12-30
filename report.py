"""Rebuild after checking evidence in both directories. Run from standalone."""

import sys
from pathlib import Path
from statistics import median

from evidence import read, scores


def build(folder):
    lines = []

    def add(t):
        lines.extend([t, ""])

    def table(head, rows):
        lines.extend(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)])
        for row in rows:
            lines.append("| " + " | ".join(map(str, row)) + " |")
        lines.append("")

    def lab(key):
        return read(str(folder / key))

    names = {"maintenance": "Maintenance", "purchase": "Procurement"}
    engines = {"flowroom": "Flowroom", "django": "Plain Django", "viewflow": "Viewflow"}
    summary = lab("summary60")
    orm = lab("orm60")
    ci = lab("intervals60")
    portfolios = lab("portfolio60")
    writes = scores("paired")

    def gate(ok):
        return "Pass" if ok else "Miss"

    add("# Flowroom M56–M60 · Local alpha evaluation")
    add("Python 3.12+ · 0.1.0a1 · Standalone core · Local artifacts only")
    add("## Decision")
    add(
        "Evaluate the alpha with a reversible pilot. The strongest reasons to adopt are release verification, case replay and controlled recovery. Keep the plain Django implementation as a reference for latency-sensitive applications. Test the workload and authorization backend you will actually deploy."
    )
    add("### Continuous PostgreSQL checks")
    for file, journal, hours, scope in [
        ("qualification", "qualification-journal", 4, "Candidate package"),
        ("soak", "endurance", 12, "Extended run started during development"),
    ]:
        if Path(file + ".json").exists():
            row = read(file)
            add(
                f"{scope} · {row['completed']:,} completed cases in {row['elapsed_seconds'] / 3600:.3f} h. Final counts reconciled. Peak process RSS {max(row['peak_kib']) / 1024:.1f} MiB."
            )
        else:
            n = (
                read(journal)[-1]
                if Path(journal + ".json").exists()
                else {"completed": 0, "elapsed": 0}
            )
            add(
                f"{scope} · {hours} h incomplete. Last saved checkpoint {n['completed']:,} completed cases over {n['elapsed'] / 3600:.3f} h. Excluded from qualification."
            )
    add(
        "The two runs overlap. Each drives roughly four cases per second, alternates domains, retries votes, settles a leased action, signals completion and replays every case. The longer job started before final package edits. Neither measures peak capacity. Independent segments are never added together."
    )
    add("## M56 · Integrated work desk")
    add(
        "Django 5.2.20 and django-viewflow 2.5.2 on a local disposable PostgreSQL server. Each timed case includes launch, claims, approvals, reservations and confirmation. Timings exclude the subsequent duplicate and conflict checks. All three use the same Django application shell, authentication, transaction boundaries and persistence helpers. Viewflow also manages native process and task rows. Flowroom uses its compiled gate and the lab ticket service. This comparison does not time a bare graph or a complete web request."
    )
    table(
        [
            "Domain",
            "Implementation",
            "Median ms",
            "P95 ms",
            "P99 ms",
            "SQL",
            "ORM ms",
            "ORM SQL",
        ],
        [
            (
                name,
                label,
                round(r["median_ms"], 2),
                round(r["p95"], 2),
                round(r["p99"], 2),
                r["sql"],
                round(orm[d][k]["median_ms"], 2),
                orm[d][k]["sql"],
            )
            for d, name in names.items()
            for k, label in engines.items()
            for r in [summary[d][k]]
        ],
    )
    add(
        "Five fresh rounds per mode, eight reviewer orders per round. The headline is the median of round medians. Tail percentiles pool 40 cases, so P99 is the maximum. SQL counts are client statements, excluding work internal to the PostgreSQL function. The shared fast path assumes stock Django User and ModelBackend. The ORM lane disables both the function and the combined action write. Earlier concurrent load trials remain in comparison/loaded and are excluded."
    )
    table(
        ["Domain", "Compared with", "Latency reduction", "Paired 95% interval", "Rounds won"],
        [
            (
                name,
                engines[k],
                f"{r['reduction_pct']:+.1f}%",
                " to ".join(f"{v:+.1f}%" for v in r["interval95_pct"]),
                f"{r['wins']}/5",
            )
            for d, name in names.items()
            for k, r in ci[d].items()
        ],
    )
    add(
        "Positive means lower latency for Flowroom. The interval enumerates all 3,125 ordered bootstrap resamples of five paired rounds. With five clusters, treat it as descriptive. An interval overlapping zero does not establish a winner."
    )
    add("### Performance targets")
    table(
        [
            "Domain",
            "SQL",
            "Desk time",
            "10% below Django",
            "Distinct bound preview ≤240 ms",
            "PostgreSQL ≤0.40 ms",
        ],
        [
            (
                name,
                gate(r["sql"] <= sql) + f" ≤{sql}",
                gate(r["median_ms"] <= ms) + f" ≤{ms} ms",
                gate(ci[d]["django"]["reduction_pct"] >= 10),
                gate(portfolios[d]["matched-varied"]["bound"] <= 240),
                gate(writes[name.lower()]["M60"]["round_ms"] <= 0.4),
            )
            for d, name in names.items()
            for r in [summary[d]["flowroom"]]
            for sql, ms in [(70, 55) if d == "maintenance" else (65, 52)]
        ],
    )
    add("### Preview scans")
    table(
        ["Domain", "Workload", "Flowroom ms", "Django ms", "Viewflow ms"],
        [
            (name, label, *[round(r[k], 1) for k in keys])
            for d, name in names.items()
            for group, label in [
                ("portfolio", "100k repeated"),
                ("matched-portfolio", "100k repeated, bound"),
                ("varied", "10k distinct"),
                ("matched-varied", "10k distinct, bound"),
            ]
            for r in [portfolios[d][group]]
            for keys in [
                ("bound", "django_bound", "viewflow_bound")
                if group.startswith("matched")
                else tuple(engines)
            ]
        ],
    )
    add(
        "Each scan compares ordered outputs. Four snapshots repeat in the 100k fixture. In bound comparisons all implementations get the same prebuilt policy evaluator. Viewflow reads its native process rows too. See portfolio60.json for adaptive and additional scans. Compare only within a row."
    )
    table(
        [
            "Domain",
            "Implementation",
            "Upgrade ms, 100k fixture",
            "Upgrade ms, 10k fixture",
            "Return hook lines",
            "Rule lines",
            "Registration lines",
        ],
        [
            (
                name,
                label,
                round(summary[d][k]["large_upgrade_ms"], 3),
                round(summary[d][k]["upgrade_ms"], 3),
                a["return_hook"],
                a["version3_rules"],
                a["graph_and_registration"],
            )
            for d, name in names.items()
            for k, label in engines.items()
            for a in [lab(d + "-exercise")[k]["lines"]]
        ],
    )
    add(
        "Upgrade timing covers one case. The line counts cover only the measured application changes. They exclude shared infrastructure and cannot establish a general productivity advantage."
    )
    add("### Standalone PostgreSQL writes")
    table(
        ["Domain", "Version", "Round mean median ms", "P50", "P95", "P99", "WAL B/case"],
        [
            (
                d,
                k,
                *[round(row[x], 4) for x in ("round_ms", "p50", "p95", "p99")],
                round(row["wal_bytes"]),
            )
            for d, versions in writes.items()
            for k, row in versions.items()
        ],
    )
    add(
        "Each case commits an empty-fact start and one vote separately. Twelve balanced rounds of 100 cases follow warm-up. The target uses the median of round means. Compact is optional. The no-fact statement template still binds a fresh run and receipt key, and the database enforces conflicts. This loopback measurement uses temporary storage."
    )
    table(
        [
            "Domain",
            "Inputs",
            "2k direct ms",
            "2k compiled ms",
            "2k cached ms",
            "Cached peak KiB",
        ],
        [
            (
                d,
                kind,
                *[round(rows[k]["median_ms"], 2) for k in ("direct", "compiled", "cache32")],
                round(rows["cache32"]["peak_bytes"] / 1024, 1),
            )
            for d, groups in read("cache").items()
            for kind, rows in groups.items()
        ],
    )
    add(
        "Separate tracemalloc passes measure peak incremental Python allocations. Nine warm trials rotate the order. Cache size 32 is optional. Prefer no cache for sensitive or unique facts."
    )
    add("## M57 · Recovery and scale")
    v = read("volume")
    add(
        f"SQLite stored {v['events']:,} events for {v['runs']:,} runs in {v['elapsed']:.1f} s using {v['disk_bytes'] / 1e9:.2f} GB. Counts were reconciled and 500 histories sampled. The migration drill aborted one page and reopened four times per domain."
    )
    table(
        ["Domain", "Migrated", "Rehearsal s", "Upgrade s", "64-worker attempts", "Winners"],
        [
            (
                d,
                r["cases"],
                round(r["rehearsal_seconds"], 2),
                round(r["migration_seconds"], 2),
                w["attempts"],
                w["winners"],
            )
            for d, r in read("rollout").items()
            for w in [read("race")[d]["workers"]["64"]]
        ],
    )
    add(
        "100,000 PostgreSQL cases split equally across rollback, ambiguous commit, poison delivery, lease expiry and compensation. The run reconciled 80,000 completions and 20,000 cancellations. Separate tests covered a real deadlock and retry, connection exhaustion, corrupt and missing history, clock regression, restore and standby promotion. Local replication uses a single machine."
    )
    add(
        "Each integrated implementation also exercises permission loss, rollback, timeout, decline and claim races. The recovery lab covers 24 concurrent upgrade races per domain and implementation, interruptions before and after commit, and 181 simulated days. See the scenarios JSON files for restart observations."
    )
    add("## M58–M59 · Developer experience")
    add(
        "Use flow.verify() to compose rules and inspect bounded counterexamples. Reduce irrelevant facts, diagnose seats that cannot be filled by distinct people, inspect stage changes in Studio, then compare historical command streams against the proposed definition. A bounded proof applies only to the modeled inputs and search limits."
    )
    add(
        "The optional Django workflow binds saved models to conditional approvals and database actions. It defaults to denying access. The host supplies authentication and tenant scope. External delivery needs an idempotent provider or reconciliation. The diff command suggests stage mappings without changing cases."
    )
    table(
        ["Domain", "Shared BPMN traces", "Flowroom µs", "SpiffWorkflow µs"],
        [
            (
                d,
                len(rows),
                *[
                    round(median(median(r["samples_us"][k]) for r in rows), 2)
                    for k in ("flowroom", "spiff")
                ],
            )
            for d, rows in read("shared").items()
        ],
    )
    add(
        "Median of per-model medians over the same structured XML and ordered ready tasks. Parsing and persistence are excluded. These 504 generated traces cover a subset of BPMN."
    )
    add("## M60 · Local distribution")
    add(
        "684 standalone tests across five interpreter builds from Python 3.12 through 3.15 including free-threaded 3.15. Nine Django tests, six pytest cases, optional Rooms adapters, 99.71% combined statement and branch coverage, Ruff, mypy and Chromium. See verification.txt. Two separate wheel builds from one source distribution produced identical bytes. The clean installation ran the standalone tests, CLI, core examples and browser checks."
    )
    mutants = read("mutations")
    add(
        f"{sum(r['detected'] for r in mutants)}/{len(mutants)} selected mutations detected. Scope is limited to the selected edits. The handbook has 326 core, 27 Django and one PostgreSQL Python blocks. Chapters share state internally. See DOCUMENTATION-REVIEW.md for the task comparison and remaining reader-validation gap."
    )
    add(
        "To reproduce, follow chapter 34 and comparison/README.md. Run python -S evidence.py for full endurance checks or add --partial for a preliminary snapshot. Run python check.py from comparison, then python -S report.py ../comparison from standalone. No publication was performed. Package ownership, license and a reporting address remain release decisions."
    )
    Path("REPORT.md").write_text("\n".join(lines))


if __name__ == "__main__":
    build(Path(sys.argv[1]))
