# Where the lightweight contracts break

> Historical evidence from the pre-hardening checkout. The revision labels refer to the original research branch. Some probes deliberately reproduce defects fixed since that snapshot. Use the current regression tests in tests/ and the [recovery replay](../protocol_v1/README.md) to verify this checkout.

This research uses the tree at d6d98d3 on research/m61-m63-prep. It changes no product code. The run covers synthetic histories in a single process per module with serial transitions. No server, real recipient, concurrency, restart by process kill, performance or deployment evidence follows from it.

## Reproduce

Use the repository root at this trusted revision. The manual probes execute selected local chapter code. Do not run them on unreviewed Markdown. The core runner needs only Python 3.12+. The optional runner also needs the isolated packages in requirements-comparison.txt. The recorded interpreter was CPython 3.13.18 with SQLite 3.46.1, Django 5.2.20 and django-viewflow 2.5.2.

~~~sh
python -S -B -m deep.replay
# In the existing optional environment, includes core
python -B -m deep.replay --optional
RAYON_NUM_THREADS=1 ruff check deep
RAYON_NUM_THREADS=1 ruff format --check deep
RAYON_NUM_THREADS=1 ruff check --select ANN deep/spec.py deep/effect_spec.py deep/business.py
~~~

Each runner starts fresh interpreters serially with hash seeds 11 and 37. Standard-library probes use -S. A changed output or missed mutation fails replay. The recorded outputs are core.txt and optional.txt. Each digest covers compact sorted-key JSON of the module's selected records. Counts indicate record lengths, not success totals. Additional assertions run before recording. Random claim IDs, database-generated timestamps and generation strings are excluded from cross-run equality. Native rollback checks compare full scalar rows within each run. To inspect an individual fixture use python -S -m deep.NAME with NAME from the table. Omit -S for parity, transaction, upgrade_policy and rollback. Use the same optional environment for all four.

The independent specification modules are spec.py, effect_spec.py and business.py. They never import the system being tested. check.py supplies strict comparison, deletion shrinking and result digests. selfcheck.py checks imports and nested type mismatches. Remaining modules translate to public commands or inspect disposable records. PLAN.md records bounds and follow-ups. For enumerated cases, approval and resource reduce mismatches by deleting one step at a time and print the reduced input. This is local reduction within 64 evaluations. The approval seed is 61150, the notice seed 61303. Literal traces are the other fixtures. A mutant is an intentionally wrong rule, input transformation or projected result compared through the same equality gate. Detection only establishes sensitivity to that error.

## Findings requiring review

### Case-local receipt collisions

The smallest timer reproduction is in claims.timer. Start a delay of one second at zero with key timer/1. This succeeds. At second 1 sweep tries to reuse that key for a tick and raises Conflict. Full replay still shows running revision 1. A distinct direct tick succeeds. In interactions.collision the two due cases are a and b. A collision on a prevents b advancing, while a collision on b leaves a committed. Never infer all-or-nothing processing from a sweep exception.

The higher-impact case is enterprise.handler. A single effect starts under settle/2. Claim creates revision 2. The receiver records the delivery, then settlement hits the previously committed start receipt. At second 2 another worker call delivers the same token again. The synthetic recipient sees two calls with one identity. queue.trial reproduces this independently with an ordinary key and an aborted acknowledgement insert. Reconcile by durable recipient key before repeating an external operation. Automatic receiver deduplication remains untested.

These are reproducible key-space integration hazards. The application supplied a previously unused start key, but internal operations later selected it. Exact-key conflict detection itself behaved as designed. No reserved namespace was identified in the reviewed contracts. A host prefix app/ separated all three tested keys in scope.namespace. Evaluate disjoint internal receipt identities or explicit reservation with a compatibility plan for existing histories. Do not rewrite old receipts. No fix is applied here.

### Two distinct policy clocks

A Team desk captures the supplied policy time. A desk created at second 1 accepted a substitute at second 3, the exclusive end of cover. A newly constructed desk denied that vote. An assigned substitute remains the owner until released, so the original reviewer can also be blocked. Rebuild the desk at decision time, recheck earlier votes and handle obsolete ownership explicitly. The retained desk result is a policy lifetime hazard. It does not show that live policy data was fetched.

A completed-stage signer can lose Team.separate eligibility even for a duplicate successful request. Trusted Store replay still returns the receipt. Treat authorization and idempotence as separate questions. Test any proposed receipt lookup against revocation and information disclosure first.

### Why verification stops

Both domains enter an undated routine task for high=False. For high=True a single tick at 86400 reaches undated escalation. A supervisor vote restores a fresh deadline. The replay shows two successive re-entries. The reduced graph distinguishes two independent sources of truncation. With neither back edge, progress was bounded at 14 explored states. The investigation loop alone truncated at 34, escalation alone at 46 and both at 64 under a depth limit of 10 and state cap of 64. These are observations on reduced graphs. They cannot explain every skipped state of the earlier 1000-state reports. Neither eventual completion nor infinite execution is established.

In scope.policy, temporary cover leaves only the excluded requester at second 1. Progress is reported violated under modeled actions. A real vote by the returning reviewer succeeds at second 2. This is a documented sampling limitation in chapter 28. Distinguish immediate lack of a modeled action from a permanent deadlock. A separation proof assumes Desk enforcement. The same requester completed an isolated raw Store control.

### Persisted parity has a narrower scope

The four valid approval paths match after commit. For a first routine vote by manager in maintenance or buyer in procurement, exercise first calls advance in its rollback trial. Flowroom rejects the wrong seat with Conflict before the shared authorization check. Plain Django and Viewflow enter that trial, roll it back and then raise PermissionError at the guard. Instrumented call order confirms the discrepancy. All three retain only the start. Treat this as a comparison-harness defect for invalid input. Move authorization ahead of trial mutation in any future negative-case comparison. No original adapter has been modified. SQLite rollback cannot undo external callbacks.

High panel labels hide partial votes. The stronger rollback probe compared plain model rows, Flowroom Instance, Entry and Assignment rows, Viewflow Process, Task and predecessor links, and the common Journal. Every trial changed native rows, then restored them exactly after the sentinel exception. The two-handle Viewflow projection still relies on the host's distinct-person rule.

## Study ledger

Each row names a runnable module. Matched means the bounded observation agreed with the stated projection, including the indicated negative control. A reproduced discrepancy is retained as a regression expectation, so a clean replay does not clear it.

| Study | Module | Observation and control | Incorrect alternative detected |
|---|---|---|---|
| 1 | approval | All words of length 0–2 over nine events, 12 generated histories and six hand paths matched. Pure transitions only for fresh current-revision commands. SQLite also checks receipt replies, pending seats and every prefix. | One voter satisfies two seats |
| 2 | deadlines | Undated and finite controls distinguished. Sample deadlines violated, progress inconclusive. | Wrong due second |
| 3 | authority | Fresh and retained cover differ. Reinstatement permits the next vote. | Inclusive end |
| 4 | delivery | Reopen, lease loss, two failures and reverse stock then budget compensation matched. | Changed reclaim identity |
| 5 | migration | Preserve/reset and absolute/restart matched. Missing disposition and exact expiry rejected. | Restart when keeping |
| 6 | parity | Valid persisted outcomes matched. Invalid first-vote error parity failed. | Sign after completion |
| 7 | audit | Independent scanner matched 401 fenced blocks. Ten selected blocks executed. | Missing block |
| 8 | parity | Recording wrapper confirmed trial before denial. Valid first vote executed twice including rollback. | Guard before trial |
| 9 | prefix | Full replay rejected altered expected revisions. Checkpoint replay trusted prior history and detected a changed suffix. | Full replay accepts bad prefix |
| 10 | rosters | Cartesian injective assignments matched capacity, queue membership and constructive votes across 64 rosters plus three exclusions. | One person fills two seats |
| 11 | claims | Default timer progressed. Start key timer/1 obstructed sweep. | Early expiry |
| 12 | claims | Nine required-vote shapes agreed with the truth table. Violations replayed to completion without primary vote. | Expiry treated as mandatory vote |
| 13 | resource | Explicit lease and message transitions, including stale signals and retry exhaustion, matched both backends. | Acknowledge at expiry |
| 14 | interactions | Ordinary settlement replayed. Key collision and partial sweep commit reproduced. | Blocking instead of observed state |
| 15 | interactions | Separation denied a completed voter's duplicate, other controls returned the receipt. | Unconditional receipt return |
| 16 | interactions | Either loop sufficed to truncate. Acyclic control bounded. | Toggle escalation edge |
| 17 | upgrade_policy | Preserved revoked vote blocked progress. After reset a fresh vote counted alone in both stores. | Opposite disposition |
| 18 | enterprise | Both samples through confirm, escalation and investigation, retry and compensation. Old response token rejected. | Negative response completes |
| 19 | enterprise | Settlement collision produced two receiver invocations, normal control one. | Different delivery identities |
| 20 | transaction | Before and after insert aborts restored old inbox and journal. Retry committed once. | Snapshot ahead of journal |
| 21 | boundaries | Both branch orders and eight schedules agreed on remaining work. One tick consumed both due tasks. | Single-branch expiry |
| 22 | boundaries | Renewal never shortened the horizon. Repeated extension consumed another revision. Reclaimed job rejected stale renewal. | Blind replacement |
| 23 | rollback | Native high-panel mutations reversed before retry in all six trials. | Retained transient rows |
| 24 | scope | Separation only through policy. Time-specific violation followed by permitted vote. | Raw transition denies requester |
| 25 | scope | Three unprefixed collisions, three prefixed controls. | Drop app prefix |
| 26 | selfcheck | Independent imports, model hints, structural equality and reduced single-vote mutant checked. | Boolean equals integer |
| 27 | fleet | Lost reply, adapter redelivery, stricter quorum and A C B service reproduced. | A B C service |
| 28 | fleet | Version and tenant constraints plus supersession matched. | Tenant quota scoped to lane |
| 29 | queue | Identical start left one event, duplicate receiver calls one set member. | Duplicate logical identity |
| 30 | queue | Aborted acknowledgement left lease intact. Expiry redelivered. Ordinary control settled. | Lost lease on abort |

## Audit of the earlier review

The original F001–F150 files remain frozen. This is a risk-based re-audit, not a rerun of every earlier ID. F001–015 gain reduced counterexamples and scope controls. F016–045 gain stepwise history, collision and rollback checks. F046–075 gain transaction and policy evidence. F076–090 gain migration and checkpoint distinctions. F091–105 gain negative parity evidence for installed adapters only. F106–120 and F136–150 remain subject to prior runtime, release and deferred matrix limitations.

For F121–135 the new evidence covers 34 distinct Python blocks previously grouped as deferred. Chapter 06 block 1 already had separate CLI evidence. Count it once. The combined manual record covers 341 of 354 Python blocks at least once. The 13 remaining blocks are 06 block 2, 08 and 09, 22 blocks 2–5, 33 block 7 and 42 blocks 3–7. Reasons include thread creation, PostgreSQL, elapsed-time sampling inside bulk, adaptive ingestion and the larger repeated-input loop. No new shell or interactive example results are inferred. Keep the prior post-signoff commands in docs/61-comparison.md and review150/README.md separate from these probes.

Ruff checks and resolved runtime annotations do not substitute for static type checking. No offline mypy executable or cached distribution was available. Further priorities are a reviewed receipt-key compatibility contract, operator-visible sweep failure isolation, policy-time binding and a shared preauthorization guard. Server isolation, actual process death, competing processes and remote delivery guarantees remain open.
