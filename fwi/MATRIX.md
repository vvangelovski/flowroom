# FWI evidence matrix

Run sh fwi/run.sh from the repository root. Each entry gives the executable witness or design artifact, observed result and qualification. Function names resolve within this directory. peers, parity, scan and visibility are in checks.py. crashes and workers are in cuts.py. retries, reconcile, rollback and window are in faults.py. scenario is in samples.py. The transcript summarizes completed assertion groups. A negative result for a protocol is a successful test of its rejection. Design and deferred items have no execution verdict.

## Artifact revisions
- FWI01 peers checked the resolved core module in a cold interpreter against the pinned path. File hashes establish inputs, not Git ancestry.
- FWI02 peers published alpha/r1 at expected 0. Head 1, original value still empty.
- FWI03 peers read pin 1 as alpha after beta became head 2. A head lookup would return beta.
- FWI04 peers checked five bytes and independently computed SHA-256 through matches_content. No authenticity guarantee.
- FWI05 peers restored pin 1 at expected 2. Head 3, history 3,2,1. No truncation.
- FWI06 peers repeated publish and restore with original preconditions. Receipts 1 and 3 survived.
- FWI07 peers changed r1 to beta. Document raised Conflict before insertion.
- FWI08 peers tried r2 at expected 0 after alpha. Stale head rejected.
- FWI09 peers could not read east pin 1 in an empty west value. Namespace selection is host owned.
- FWI10 peers overwrote bytes with ALPHA while retaining digest. matches_content failed and journal reconstruction raised Unverified. No attack on immutable object internals.

## Events
- FWI11 peers checked the ledgerroom module origin. Only the supplied package was imported.
- FWI12 peers compared the entire Event to oracle.EVENT including size, owner, digest, expected and null source. Revision identifies the pin.
- FWI13 parity appended r1 to Journal with an independent SQLite commit. Logical reopen only.
- FWI14 parity appended the same event twice. Stream length stayed one.
- FWI15 parity changed body, actor, stream or revision under one ID. Both implementations raised Collision.
- FWI16 parity rejected revision 2 first, a second ID at 1 and a gap to 3. Ordered 1,2 accepted.
- FWI17 parity repeated r1 in west and used alt in another east stream. Histories remained distinct.
- FWI18 parity read empty before delivery and after rejected future append. A missing event cannot authorize visibility.
- FWI19 peers constructed a new Lab over the same files and read the original event. crashes additionally uses separate interpreters.
- FWI20 parity ran the same append/read assertions against MemoryStore and Journal. No batch, projection or provider parity.

## Protocol
- FWI21 PLAN.md and oracle.py were committed before probes. rollback protects the later type-equality correction.
- FWI22 fixture starts a durable flow with the request and original bytes. peers checked replayed normalized facts before delivery.
- FWI23 peers compared persisted artifact tuple with DOC including request, tenant, key, revision, owner and digest.
- FWI24 peers checked canonical event equality. ack cannot substitute for an event receipt.
- FWI25 visibility settled an actual claimed effect and checked current against replay. Completion is local.
- FWI26 scan accepts only completed plus both matching inventories. window falsifies cached reads.
- FWI27 crashes observed publish, append and settle frontiers in order. Separate files and separate commits.
- FWI28 crashes appended then exited before receiving the host result. Fresh retry converged with one event.
- FWI29 visibility acknowledged without publication. Workflow completed while the oracle quarantined it.
- FWI30 Lab.repair under intact monotone inputs reached visible and repeated unchanged. window limits this result.

## Exit cuts
- FWI31 crashes before exited after claim. Neither receipt existed. Reclaimed after expiry.
- FWI32 crashes published exposed only artifact 1. No event until repair.
- FWI33 crashes mid exited after SQL insert before commit. No event on fresh read.
- FWI34 crashes appended retained both receipts with a pending workflow. No duplicate event on repair.
- FWI35 crashes checked exited after revalidation before settlement. Both receipts survived.
- FWI36 crashes advanced exited after settlement. Completed revision 3 survived, with no new claim.
- FWI37 crashes published interrupted repair again after append. Final history length 5 includes two reclaims.
- FWI38 child check reconstructed state in a new interpreter for every cut. This models process loss only.
- FWI39 crashes invoked two successful recovery passes per cut and compared full local history and receipts.
- FWI40 scan compared replay to current and verified the same business outcome. Histories differ by reclaims and random claim keys.

## Worker interleavings
- FWI41 workers released two claim processes through pipes. Exactly one returned a job. Dispatch order unknown.
- FWI42 workers claim at 3 with lease 2 refused at 4 and reclaimed at 5 with lease revision 3.
- FWI43 workers rejoined slot at 2. Superseded generation could not finish its live lease.
- FWI44 workers old pulse at 3 returned None. No wall clock assumptions.
- FWI45 workers published after losing ownership. Stale publication succeeded, current retry reused pin 1. Leases do not fence external writes.
- FWI46 workers raced two next-revision event IDs. One winner and one stale response. Winner identity intentionally unspecified.
- FWI47 workers substituted expired lease 2 in current job. Conflict, then valid lease settled.
- FWI48 workers released two repairers after a publication crash. One advance, history length 4. Second may observe busy or done.
- FWI49 window lost an event after a positive check. Cached receipt stale, subsequent scan quarantined. No atomic reader proof.
- FWI50 workers contested beta/r2 and gamma/r3 at expected 1. Exactly one coherent next row. peers shows both immutable forks alone succeed.

## Retry identity
- FWI51 fixture, DOC and EVENT use r1 throughout. Claims can change without changing this ID.
- FWI52 peers repeated the identical host transaction and counted one persisted row.
- FWI53 peers changed bytes while retaining r1. Conflict. rollback demonstrates the limit after history loss.
- FWI54 peers changed actor to B. Host refused it. parity separately collided on actor. Document does not authenticate actors.
- FWI55 peers reused r1 with different bytes in west without changing east. reconcile moved the east row to west and detected loss.
- FWI56 peers restored revision 3 instead of 1 under the original restore request. Equal bytes did not mask changed source.
- FWI57 parity delivered next at 2 before 1, then delivered in order. Initial refusal did not consume the ID.
- FWI58 parity replayed r1 after revision 2. Same event returned without reordering.
- FWI59 rollback restored the empty artifact backup. Raw beta/r1 became revision 1 again. Surviving ledger raised Collision. peers also rejects a new expected head after logical restore.
- FWI60 retries spent both failed attempts. Reopen showed blocked and no claim. Operator intervention required.

## Compensation
- FWI61 retries left an orphan after cancellation and retained its bytes for review. No automatic deletion.
- FWI62 reconcile removed a referenced artifact while workflow was pending. Repair rejected the dangling reference.
- FWI63 reconcile superseded alpha with beta. Pin 1 and its retry survived. Single-intent policy holds additional heads for review.
- FWI64 reconcile removed the completed event receipt. Neither retry fabricated a replacement.
- FWI65 scenario cancel withdrew an approved case before reserve. No job or artifact. No retroactive vote deletion.
- FWI66 retries revoked host permission after publication. No history or receipt changed.
- FWI67 scenario undo failed the first release. No immediate re-claim, compensating after reopen.
- FWI68 scenario undo retried with same token. Repeated release event and settlement produced one release and cancelled state.
- FWI69 reconcile held ten damaged fixtures through two repair calls each. Quarantine is a classification, not a persistent queue.
- FWI70 retries recorded operator M, reason and request as a hold in a review stream. Retry deduplicated and altered note collided. No automatic reinstatement.

## Inventory and repair
- FWI71 scan enumerated raw artifact and event rows plus replayed workflow facts. Dedicated fixture databases only.
- FWI72 reconcile removed workflow revision 2, producing Conflict. A separate missing document prefix raised Unverified.
- FWI73 reconcile injected duplicate event content under another ID. Oracle rejected it. Exact duplicate tuples also rejected.
- FWI74 reconcile damaged digest. Both guard and oracle held the case. Matching size alone is insufficient.
- FWI75 reconcile changed artifact actor or tenant. Both mismatches held, independent of bytes.
- FWI76 rollback restored workflow alone to intent. Existing artifact and event reused unchanged. A coordinated rollback has no trusted external witness here.
- FWI77 rollback compared prepublication inventory with current receipts. window proves a previously valid snapshot can become stale.
- FWI78 reconcile moved the first event to revision 2. A subsequent append at 3 failed the contiguous-prefix check.
- FWI79 visibility compared full histories and inventories after another repair. No extra entries.
- FWI80 visibility and window both constructed completed cases with missing evidence. They are impossible under the stated healthy ordering assumptions.

## Sample workflows
Each sample uses the real high route with two panel votes, a final signature and a reservation. The happy ending requires an affirmative signal. Replacement and duplicate behavior use Fleet. These tests use scripted actors and an authorized synthetic fixture.
- FWI81 scenario maintenance happy reached completed through safety, quality and manager.
- FWI82 scenario maintenance gap remained at reserve without an event. Expiry and delivery repaired it.
- FWI83 scenario maintenance duplicate repeated both receipts and finish. One response transition.
- FWI84 scenario maintenance replace fenced the earlier generation and retained the logical token.
- FWI85 scenario maintenance restart reopened after both commits, reclaimed and confirmed.
- FWI86 scenario procurement happy reached completed through finance, director and buyer.
- FWI87 scenario procurement gap reopened with only the artifact. Retried delivery completed.
- FWI88 scenario procurement duplicate retained exactly one event and the original settlement.
- FWI89 scenario procurement replace changed the lease while preserving token and rejected stale finish.
- FWI90 scenario procurement restart rebuilt from a new connection and replayed completed. Sample restarts use connection close, process exits are separate.

## Interpretation and preparation
- FWI91 classify requires exact typed receipts and completed. Observations outside a consistent cut require revalidation.
- FWI92 crashes converged with available storage, authorization, a future poll beyond expiry and no further loss. No unconditional liveness result.
- FWI93 visibility is the minimal early-ack trace. One start, one claim, one success, zero external receipts.
- FWI94 window and rollback rejected unsafe cached authorization and Boolean metadata. The latter initially fooled the oracle.
- FWI95 run.sh compares normalized outcomes under two seeds using the README commands. Race order and database bytes excluded.
- FWI96 PLAN.md and README define limits. No hardware failure, distributed transaction, thread safety or provider guarantee.
- FWI97 checks.fixture and host.Lab.init generate disposable synthetic inputs from scratch. No downloaded records.
- FWI98 README resource plan bounds active cases, process pairs, SQL waits and cleanup. No throughput study.
- FWI99 README provides a deferred benchmark protocol. No measurements taken.
- FWI100 This matrix maps every requested item. The final handoff contains hashes, rerun results and unresolved risks.
