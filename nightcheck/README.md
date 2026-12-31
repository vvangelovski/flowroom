# Phase 1 bounded workflow checker

> Historical evidence from the pre-hardening checkout. The revision labels refer to the original research branch. Some probes deliberately reproduce defects fixed since that snapshot. Use the current regression tests in tests/ and the [recovery replay](../protocol_v1/README.md) to verify this checkout.

The highest-priority finding is a return delegation that succeeds only after an active task is renamed. This directory contains research and tests against the inherited engine at 96cecba. No production changes are included. See PLAN.md for the questions, independent assumptions and finite limits. The earlier deep and review150 records belong to their original revisions.

## Read-only review

From the repository root, use Python 3.12+ with assertions enabled. These commands use the standard library, serial actions, in-memory SQLite and temporary local files. The recorded interpreter was CPython 3.13.18. Keep the frozen evidence file intact.

~~~sh
set -eu
python -S -B -m nightcheck.lineage
python -S -B -m nightcheck.hazards
python -S -B -m unittest -v nightcheck.test_checker tests.test_hardening tests.test_boundaries tests.test_operations.Policy.test_delegation_cycle tests.test_operations.Policy.test_diversity tests.test_engine.GraphTests.test_compensation tests.test_review150.Review.test_versions tests.test_review150.Review.test_roles
scratch=$(mktemp -d)
for seed in 11 37
do
  PYTHONHASHSEED=$seed python -S -B -m nightcheck > "$scratch/$seed.jsonl"
  cmp nightcheck/evidence.jsonl "$scratch/$seed.jsonl"
done
RAYON_NUM_THREADS=1 ruff check --no-cache .
RAYON_NUM_THREADS=1 ruff format --no-cache --check .
~~~

The JSONL rows have a group and zero-based ID. Every run regenerates them. Some rows **record suspected defects** for review. A successful comparison means the observations reproduced. A later correction should change those observations. Review the deltas without replacing the original transcript.

## Ranked findings for the reviewer

1. **High, delegation lineage.** Chapter 29 specifies no return to an earlier holder until release. In lineage row 2 the only seat starts with A. A delegates to B. The plan renames review to panel and retains B and activation 1. A fresh Review desk then accepts B delegating to A, advancing revision 4 to 5. There was no release. Rows 0 and 1 reject this with Delegation cycle on the original definition and on an upgrade retaining the path. Row 3 permits return after release and reassignment. Inspect ReviewDesk._check_delegate in flowroom/review.py and Upgrade.convert in flowroom/upgrade.py. Looking up the current path in old snapshots loses prior holders. Validate continuity across rename and distinguish genuine new activations and releases. This case involves eligible actors. It does not show that an ineligible user can approve.
2. **Medium, inconsistent settlement validation.** In hazards.tokens claim an ordinary effect, try an acknowledgement with True instead of token 1, settle the original job, then repeat the malformed acknowledgement. The first call conflicts and the last returns completed. Float 1.0 behaves the same way. Integer 2 conflicts both times. Revision remains 3 and history is unchanged on replay. Compare graph.positive with the prior-receipt comparison in Store.settle. Numeric equality may mask type differences. This probes malformed jobs outside normal worker usage. No duplicate external send or extra durable write was observed.
3. **Low, possible type-check failure.** flowroom/access.py declares the same local policy annotation twice at lines 70 and 75. This is a source observation only. A strict checker was unavailable offline. Verify before classifying it as a failure.

Expired cover was denied at second 3 in the retained-desk probe. The old inbox still showed the seat, whereas a freshly constructed desk hid it. Chapter 15 explicitly scopes read permissions to desk creation time. The old timer spelling and normal application key each allowed one sweep. The reserved spelling was rejected. Unknown approval targets, including a non-task at the old name, were rejected at both verifier limits. None of these controls justifies a new defect claim.

## Reusing the explorer

Supply hashable states, a deterministic finite sequence of unique action labels and successors, and a terminal predicate returning a string or None. Use the exact terminal string completed for the reachability target. All steps have unit cost. For example, run this from the checkout.

~~~sh
python -S -B - <<'PY'
from nightcheck.search import explore
from nightcheck.graphs import replies
space = explore(True, replies((False, True)),
                lambda pending: None if pending else "completed",
                states=4, depth=4)
print(space.report())
assert space.cycle() == ((), ("False",))
assert space.cycle(closed_only=True) is None
PY
~~~

Breadth-first discovery gives one shortest prefix per state. The first matching prefix answers witness queries. Cycle search minimizes stem plus nonempty return path by a separate breadth-first search from each reachable root. A closed component requires a return from every reachable state and no cutoff. A deadlock is a nonterminal without successors and without a cutoff. A trapped state has no route to completion or any unexplored successor. A cancelled terminal can therefore be trapped without being deadlocked. An empty path denotes the initial state. Null denotes no observed witness. States cut by a depth or state limit cannot establish impossibility. Missing paths without cutoffs establish only finite-model unreachability.

No scheduler fairness is assumed. The checker allows any listed action, excludes silent waiting, and treats a closed nonterminal cycle as a potential livelock under continuing steps. An escapable cycle can repeat indefinitely in the abstract model if an exit is never selected. Neither case proves behavior over arbitrary production executions. The quotient ignores revision numbers and activation identifiers when irrelevant to eligibility. Adapters use actual revisions and fresh tokens on replay. Merged abstract states do not exhaust all concrete histories.

## Interpreting the studies

- **Approvals.** graphs.py generates 64 combinations of constant routing flags, two branch destinations per gate and four role configurations. An action such as xA means actor A takes seat x. The model tracks partial votes and actors spent on completed stages where separation applies. panels.py reconstructs representative prefixes, compares offered inbox actions and commits votes through Team desks. Each recorded snapshot is checked against replay. Across 220 abstract states and 216 edges no independent budget was exhausted. Completion was unreachable in 36 graphs ending in deadlock and 12 with closed cycles. Twelve had completion without deadlock. Four had both outcomes. Row 42 can deadlock after xA because only A can cover y. The shortest success is xB then yA. No withdrawal or operator rescue is modeled.
- **Proof scope.** The native verifier truncated in 12 approval fixtures. In 30 independently noncompleting models it proved that completion requires b. This is consistent with a conditional safety claim. It does not promise that b can be reached. Compare approval row 4, whose shortest loop is xA then zC. A structural delay cycle with no exit was separately rejected. The engine's analysis uses different state identities and search bounds.
- **Dependencies.** Two waits depend on one another in the host protocol. With no bootstrap message there is a deadlock at the initial state. The public analyzer can supply external events independently and reports two completions. With one seed, the host permits the other message after the first branch finishes. This difference is a boundary assumption. In signals, false reopens a wait and true completes. False alone gives a closed loop, both permit escape, and true alone has no loop. Replaying a previous activation token after re-entry conflicts.
- **Effects.** orders.py explores 53 states and 76 edges. Four states have unexpanded successors at depth 10. The shortest completion is claim, ack, complete. Cancelling after acknowledgement requires release. Cancelling before claim emits no undo. The dispatch model uses one-second leases and two explicit failures before blocking. It includes operator retry, one simulated lost acknowledgement per uninterrupted lease sequence and stable delivery identity. The redelivery path simulates three invocations with two distinct logical tokens including compensation. There is no remote receiver. No general progress or exactly-once claim follows.
- **Migration.** The clock step expiry advances the host from second 1 to 3, not the database revision. It ends leave cover. A separate control rejects conversion at the old task deadline of second 5. Four keep/reset and restart/preserve combinations compare stage, revision-checked writes, vote, owner and due time against SQLite. The labels model a selected rescue protocol including supervisor withdrawal or release and the returning member's vote. No complete enterprise authorization model is implied. The first draft omitted the owner's direct vote and falsely reported deadlock. A regression now guards that oracle correction.
- **Controls.** test_checker.py checks shortest traces, open frontiers, a cycle with a dead-end exit and deliberately wrong identity, dependency, compensation, expiry and closed-cycle interpretations. Independent modules search.py, graphs.py, policy.py and effects.py use no production imports. Real concurrency, infrastructure failures, large graphs, benchmarking and server backends were excluded.
