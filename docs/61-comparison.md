# Compare persisted approvals

This preparation covers four successful approval paths. The original integrated survey described in [qualification](34-qualification.md) needs the external desk, policy implementations and datasets. The standalone tree at 3ed0896 also lacks the M30 and M55 source trees, the sibling Room fixtures and the raw JSON consumed by evidence.py. The new comparison package cannot supply those inputs. The paired lab compares Flowroom versions, shared_corpus compares BPMN readiness, and performance.py exercises standalone operations. None measures these three adapters together.

## Repeat the correctness check

From the repository root with Python 3.12+ and uv, use a fresh shell. Keep assertions enabled.

~~~sh
set -eu
python -S -m unittest -v tests.test_boundaries tests.test_engine.GraphTests.test_orders
lab=$(mktemp -d)
uv venv --python python "$lab/env"
. "$lab/env/bin/activate"
uv pip install -r requirements-comparison.txt ruff==0.17.8
uv pip freeze > "$lab/packages.txt"
python -m comparison > "$lab/sqlite.jsonl"
cmp comparison/sqlite.jsonl "$lab/sqlite.jsonl"
ruff check .
ruff format --check .
~~~

The recorded run used CPython 3.13.18, SQLite 3.46.1, Flowroom 0.1.0a1, Django 5.2.20 and django-viewflow 2.5.2. Resolved dependencies were asgiref 3.14.0, django-filter 26.2, django-fsm 5.1.2, django-jsonstore 26.11.0 and sqlparse 0.6.1. The source-only lab uses its own settings and temporary file. No optional packages enter the core wheel.

Read comparison/sqlite.jsonl as one array per case and adapter. Each pair is the command actor and the persisted step **after** committing. Desk starts the case. The four independent oracles in comparison/cases.py yielded 12 matching traces and 42 committed commands.

| Case | Voters in order | Steps from start through sign-off |
|---|---|---|
| Maintenance routine | quality, manager | routine, sign, completed |
| Maintenance high | safety, audit, manager | panel, panel, sign, completed |
| Procurement routine | finance, buyer | routine, sign, completed |
| Procurement high | director, finance, buyer | panel, panel, sign, completed |

## What the comparison establishes

Each adapter receives the same domain, high flag and identities. The host checks role eligibility and distinct actors on committed votes. The first two domain roles can handle routine work. High work takes two distinct votes from three eligible roles. The fourth role signs. Each start or vote uses one outer Django transaction with a unique per-case revision journaled alongside the workflow change. Before the first real vote the runner rolls back a trial vote and journal insert, checks the initial step and journal count, then retries. It reads state again through fresh ORM queries after every commit and checks the full journal. This checks visible rollback and committed transitions on one connection. It does not simulate a power failure.

* Plain Django locks and updates a row with JSON votes.
* Flowroom uses its Django integration, native quorum, receipts, assignment rows and definition snapshots. The host has already checked the vote before calling send. The permissive callback is only for this isolated fixture.
* Viewflow executes StartHandle, If, Handle and End against actual Process and Task records. Two sequential handles normalize to panel. The shared journal records who voted. Eligibility and voter uniqueness live in the host. There is no native competing human assignment or quorum test here.

The models deliberately stop after sign-off. The full samples continue to reservation and confirmation. Escalation, rejection, authentication, UI, outbox delivery, migration, replay guarantees and concurrent voter authorization are outside this comparison. Native histories, savepoints, schema and SQL counts differ. SQLite does not enforce PostgreSQL row locks. Do not rank implementations from this runner or time its migrations, rollback probes or verification reads.

The separate boundary tests exercise duplicate tick receipts, revoked prior votes, worker reconnection after delivery with a stable token, live lease exclusion and version pinning. External deduplication remains the handler's job. The SQLite connections act in sequence. Registering v2 tests coexistence, while explicit migration has separate engine tests.

## After sign-off only

Use an unprivileged user on a dedicated Linux host with space for temporary clusters, backups, logs and WAL. Review the selected workload and storage budget first. Use a fresh Bash shell at the exact committed revision for each group below. Repeat this setup per group. Save the printed directory even on failure. Record hardware, filesystem, available space, host isolation and deviations alongside the manifest.

~~~sh
set -euo pipefail
out=$(mktemp -d "$PWD/../flow-evidence.XXXXXXXX")
echo "$out"
git rev-parse HEAD > "$out/revision"
git archive HEAD | tar -x -C "$out"
cd "$out"
uv venv --python python env
. env/bin/activate
uv pip install -r requirements-postgres.txt -r requirements-comparison.txt
uv pip freeze > packages.txt
python -VV > interpreter.txt
capture() {
    local label=$1 rc=0
    shift
    printf '%q ' "$@" > "$label.command"
    "$@" > "$label.stdout" 2> "$label.stderr" || rc=$?
    printf '%s\n' "$rc" > "$label.exit"
    return "$rc"
}
seal() {
    find . -maxdepth 1 -type f ! -name SHA256SUMS -print0 | sort -z | xargs -0 sha256sum > SHA256SUMS
}
trap seal EXIT
~~~

Exit the shell after each group to seal the directory. Preserve generated JSON, logs, manifests and checksums together, including partial outputs. Never reuse a directory for retries. The launchers use the pgserver package and disposable local clusters. Do not point scripts at a deployed database.

### PostgreSQL correctness

~~~sh
capture boundaries python cluster.py pg_boundaries
capture approvals python cluster.py comparison
grep '^\["' approvals.stdout > approvals.jsonl
cmp comparison/sqlite.jsonl approvals.jsonl
~~~

Require six passing PostgreSQL tests including one winner from two synchronized independent claimants. Inspect stderr and the complete server output. The comparison uses Django's PostgreSQL backend. The boundary tests use PostgresStore. Keep both sets of results separate.

### Benchmarks

~~~sh
capture standalone python -S performance.py
~~~

Keep perf-*.json. For a separate paired run, supply trusted unpacked baseline directories in M30 and M55 as absolute paths and record their exact revisions. Without those inputs skip this command.

~~~sh
test -d "${M30:?}/flowroom"
test -d "${M55:?}/flowroom"
capture paired python cluster.py paired "$M30" "$M55"
~~~

Retain paired.json with individual case samples and round WAL deltas. Check twelve measured rounds of 100 cases per domain and version, excluding warm-up. Report median round means and failures. The hardcoded M60 label identifies the current checkout in this script. Always attach its actual hash. A controlled three-framework benchmark still needs a separately reviewed measurement harness and workload.

### Recovery and contention

~~~sh
capture database python pg_lab.py
capture race python cluster.py race
capture faults python cluster.py faults
capture resilience python cluster.py resilience
capture replica python cluster.py replication
~~~

The first command includes broader measurements and dump/restore verification. Keep postgres.json, operations.json, restore.json, race.json, faults.json, resilience.json and replication.json. Verify delivery reconciliation after restore and inspect all exceptions. Temporary database files and dumps disappear on teardown. These scripts retain summaries where they do not emit individual events. Arrange additional instrumentation before launch if event-level evidence is required.

### Endurance

Run each command with its own fresh setup. Never combine intervals.

~~~sh
capture qualification python endure.py qualification --attempts 1
~~~

~~~sh
capture extended python endure.py soak --attempts 1
~~~

Pair qualification.json with qualification-journal.json and soak.json with endurance.json. Require a reconciled final segment of at least 14,400 or 43,200 seconds respectively and matching completed counts. Retain interrupted journals as incomplete. A missing output or failed command cannot establish qualification.
