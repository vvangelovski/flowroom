# Lightweight review

> Historical evidence from the pre-hardening checkout. The revision labels refer to the original research branch. Some probes deliberately reproduce defects fixed since that snapshot. Use the current regression tests in tests/ and the [recovery replay](../protocol_v1/README.md) to verify this checkout.

Use the repository root, an assertion-enabled Python 3.12+ and a separate environment with the optional dependencies in docs/61-comparison.md. The measured evidence here consists of outcomes only. See ledger.md, tests/test_review150.py and tests/test_boundaries.py. The trace digest is in trace.sha256.

~~~sh
python -S -m unittest tests.test_review150 tests.test_boundaries tests.test_engine.GraphTests.test_orders
python -S -m review150.apps
python django_demo.py
python django_checks.py DjangoTests.test_declared_workflow DjangoTests.test_declared_rollback
python -m review150.django_probe
python -m comparison > /tmp/flowroom-local.jsonl
cmp comparison/sqlite.jsonl /tmp/flowroom-local.jsonl
sha256sum -c review150/trace.sha256
python -m review150.examples
~~~

The example runner executes trusted Markdown from this reviewed revision in fresh interpreters. Review new content before rerunning. The ledger indexes root and docs Markdown fences by opening line, plus inline command mentions and CLI table rows. Python success applies to the chapter as a unit. Shell syntax checks do not execute commands. Tutorial and CLI observations are separate in ledger.md. Studio and browser steps remain manual. After separate approval, install requirements-dev.txt and use python verify.py --full --docs-only for the complete non-PostgreSQL Python chapters, including threads and larger inputs. Use python pg_lab.py separately for chapter 08. See docs/61-comparison.md for isolation and evidence capture. Do not execute every shell block as one script.

## Bringing an existing Django approval across

Inventory each status, permitted actor, stale-write rule, pending timer, external send and retry key. Map the model primary key to a stable case ID. Replay sanitized samples through both policies without external calls and compare pending seats, votes and terminal outcomes. Select one writer per case. Start new cases on the new definition and drain unmappable work on its old version. Use one database transaction for model and case changes. Route provider calls through an idempotent outbox. Before switching back, reconcile outstanding leases, provider keys and revisions. Never import another engine's history as Flowroom receipts.

## Troubleshooting

* For CLI exit 2 read stderr and check JSON shape and target names. For verify exit 1 inspect each rule and truncation. Procurement violates the deadline check and its progress is unresolved.
* For an absent assignment check the seat, owner, requester exclusions, previous approvals and current roster. Rebuild the desk with current UTC seconds. Filter by tenant before exposing results.
* For a stale write reload the case and review the current revision. Only retry identical commands with an existing key. For a stale lease inspect the new owner and reconcile the downstream token before any new send.
* For blocked effects check handler registration and the last failure. Use an authorized retry with a reason after addressing the cause. For incomplete archives stop and obtain a complete trusted export before importing into an empty target.

## Archive regression

From a clean source checkout with setuptools 84.2.1 available locally, create a small source archive and compare required files with the checkout.

~~~sh
archive_dir=$(mktemp -d)
uv build --offline --sdist --no-build-isolation --out-dir "$archive_dir"
python -S review150/check_sdist.py "$archive_dir"/*.tar.gz
~~~

This tests the source distribution. The wheel intentionally contains the core package and guide. The review150 folder contains checkout-only review tools. The ledger refers to Review methods in tests/test_review150.py and Boundaries methods in tests/test_boundaries.py. The optional Django tests named declared_workflow and declared_rollback are in django_checks.py. References to docs/NN identify the chapter with that numeric prefix. The versions compared in F093–F096 are upstream documentation snapshots, with no installation or service call. The other comparison outcomes come from the installed packages and the local fixture. No claims of performance or milestone acceptance follow from these checks.
