# Which receipt can a recovering worker trust?

A workflow can be completed while its publication event is missing. In the smallest example an early acknowledgement skips both writes. A harder example loses an event between the worker's final check and settlement. The workflow accepts the valid lease in both cases. Treat completion as local evidence. Before serving the result, resolve the pinned revision and compare its content and the matching event with the authorized intent. Hold discrepancies for review. Even a fresh scan can go stale.

Read [the prior expectations](PLAN.md), [the 100-item evidence matrix](MATRIX.md) and [the normalized run](evidence.txt). This directory is a test host excluded from the package. No production dependency, framework, network or service is required. The peer sources must already be present. The public replay uses Storeroom 9c536ad and Ledgerroom 2241cb1. All seven source files match the original input hashes. Run on Linux with Git and GNU coreutils.

## Run in the pinned workspace

Use CPython 3.12 or newer on Linux with assertions enabled. Keep the two source exports read-only. The runner checks hashes and imports the peer packages directly. It exits on any failed assertion or child status mismatch. Use a fresh output directory so a failed run cannot overwrite the evidence.

From the repository root, stage the pinned public sources once per shell. Only preparation requires network access. Keep this directory outside the checkout.

~~~sh
export FLOWROOM_PEERS=$(mktemp -d)
sh fwi/prepare.sh
~~~

~~~sh
set -eu
out=$(mktemp -d)
for seed in 11 37
do
  PYTHONHASHSEED=$seed sh fwi/run.sh > "$out/$seed.txt"
  cmp fwi/evidence.txt "$out/$seed.txt"
done
sha256sum "$out/"*.txt
python -S -B -m unittest tests.test_fleet_durability tests.test_settlement_tokens tests.test_hardening.Receipts tests.test_engine.GraphTests.test_orders tests.test_engine.GraphTests.test_compensation tests.test_boundaries
export RAYON_NUM_THREADS=1
ruff check --no-cache .
ruff format --no-cache --check .
MYPYPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger" python -m mypy --strict --cache-dir=/dev/null --follow-imports=silent fwi
~~~

For one diagnostic use the same mounted inputs and a direct assertion group.

~~~sh
PYTHONPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger" python -B -S -c 'from fwi.faults import rollback, window; rollback(); window()'
~~~

The transcript normalizes away temporary paths, claim IDs, the winning process and whether a second repairer saw a busy lease or the finished state. The paired checks assert membership in the allowed result set. Do not compare raw SQLite files, infer exhaustive schedules or reuse the sample identifiers outside these disposable fixtures.

## Ownership and replay

1. Flowroom owns intent, approvals, leases, command receipts and replay. The one-effect fixture stores the complete tiny intent in start facts. The field key_name avoids the command key argument. The two domain examples have their own approval paths. They use a fixed authorized publication rather than a general intent parser.
2. The host serializes artifact updates with BEGIN IMMEDIATE in art.db. It reconstructs a Document from immutable revision rows, checking sequence, digests and restored content. It compares actors separately. Two immutable values can both fork head 1. Their host must choose which value becomes authoritative.
3. Journal implements the Ledgerroom Store protocol in events.db. It binds event ID per tenant, checks exact Event equality before next-revision order, and commits independently. Its durable flag describes local persistence across reopen. No transactional outbox, tamper resistance, portable provider behavior or physical durability is implied.
4. Only then does the worker settle in workflow.db. Repeated recovery validates retained rows before returning success. Before lease expiry a second repairer may find no work. After expiry the same approved operation can be reissued. A revision CAS can choose beta in one store and gamma in another. No rule here atomically chooses the same winner across stores.

The fixed reader expects a dedicated single-intent inventory. This strict policy holds unrelated extra rows too. A production host would need scoped inventories, global ID allocation within a tenant, conflict adjudication, independent authorization, protected receipts and a stable read or fencing protocol. Tenant selection is caller supplied. A revoked permission flag is an injected decision, not an identity service. The study assumes integer seconds, healthy local SQLite and no writer tampering during ordinary recovery. It simulates damage separately using test-only SQL and closed database copies.

When a receipt is missing, stop external redelivery until intent, original request, receiver outcome and restore provenance agree. Do not overwrite an existing pin. Restore to a new revision with explicit source and authority. Compensation in these samples records a new release event and retains the original artifact. A reviewed hold records operator and reason. Neither action reconstructs lost information. If all three databases roll back together, external evidence is needed to distinguish a forgotten successful operation from one that never happened.

## Resource envelope and deferred experiment

The correctness runner processes one temporary case at a time with three small databases and at most one closed-file backup. Only the four paired process probes release two children together. They use pipes to stage contenders. Each child has a six-second safety alarm, the parent has a 45-second bound and host journal connections use a one-second lock timeout. Flowroom keeps its default SQLite timeout. A cut exits only the disposable child with code 73. A timeout is a failed run. Stop on contention. These bounds are safety limits, not measurements.

No benchmark was run. After separate approval on an isolated machine, first reproduce the commands above. Keep the following benchmark separate from correctness and crash injection.

- Freeze commit, input hashes, interpreter, SQLite version, filesystem, journal and synchronous settings, CPU and memory limits. Record seeds and exact CLI. Use synthetic data on an empty local volume.
- Compare initial publication, recovery after publication and no-op retry separately. Generate each case with checks.fixture, then prepare the second group with lab.publish() and the third with lab.repair(1). Record setup separately. One sample is one lab.repair(3) against its own fixture. Never include a child exit or concurrent race in that sample.
- Before any measurement implement a dedicated approved driver with a monotonic clock around that call only. Count queries and commits per database with SQLite tracing in a separate diagnostic pass. Start with one serial worker. Predeclare repetitions, storage ceiling, timeout and stop criteria. Randomize scenario order from a saved seed. Do not treat the whole correctness script as a benchmark.
- Save raw JSONL per attempt including group, index, seed, elapsed units, outcome, exception, query counts, bytes, revisions and scan result. Require visible, identical repeated recovery and intact replay outside the measured interval. Retain failures and partial runs. Report denominators, distributions and failure counts by group. No extrapolation to server databases, outages or real service providers.
