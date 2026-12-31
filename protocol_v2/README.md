# Historical settlement and current visibility

A successful settlement is still part of history after compensation. The original receipt alone cannot establish that the effect is active now. This suite is a read-only research projection for one fixed receipt. It grants no write, retry, repair or access permission.

## Portable replay

Use Python 3.12+ from the directory containing protocol_v2. Copy just this directory onto a clean Flowroom main checkout or into an empty working directory. No install or peer inputs are required. The native boundary test skips when the local Flowroom package is absent.

~~~sh
set -eu
python -B -S -m unittest discover -s protocol_v2 -t . -v
python -I -B -S protocol_v2/verify.py protocol_v2/export.json
out=$(mktemp)
python -B -S -m protocol_v2.generate > "$out"
cmp protocol_v2/export.json "$out"
~~~

The verifier accepts one or more local filenames as data. It requires the exact ten cases in any order, fewer than 65,536 bytes, UTF-8 JSON, exact field sets and types, unique object keys and unaltered observations. It separately checks decisions against prefixes of the valid settlement and compensation chain. It imports neither the generator nor the evaluator. The tests also compare with the table in [EXPECT.md](EXPECT.md), frozen before development. Retain the supplied export for comparison.

Optional developer checks with tools already installed:

~~~sh
ruff check protocol_v2
ruff format --check protocol_v2
python -m mypy --strict --follow-imports=silent protocol_v2
~~~

## Reading the projection

The authenticated reference is east, r1, revision 1, pin alpha. The first valid settlement sets historical true. Later invalid or foreign compensation leaves that fact intact but makes current conflict. Invalid order, an inconsistent artifact or a tip behind the supplied history is a conflict. An empty history, unavailable tip or incomplete valid prefix is unknown. A complete compensation gives reversed even when the artifact has been removed. Only a complete unreversed settlement and matching artifact give active.

The supplied observations give one active, two reversed, four unknown and three conflicts. Nine have historical true. A duplicate stored compensation is invalid. An identical request retry should return its existing receipt without another entry.

## Evidence boundaries

- **Native Flowroom.** One publish effect with a release undo leads to a wait. The test maps successful acknowledgments at save and ~undo to the two logical events. It excludes claims and cancellation commands. After cancellation and release, reopening SQLite and retrying the original settlement returns the original snapshot. Replay remains cancelled, an opposite outcome conflicts and no work is claimable. A copy made before cancellation still replays the earlier snapshot. Supplying the retained tip of two makes that prefix unknown.
- **Host policy.** The artifact observation, authenticated receipt, sequence assignment and independent fresh tip are external. During outstanding cancellation the test withholds the tip to prevent an active answer. Flowroom does not implement this visibility policy. An operator must establish that outstanding reversals are visible or withhold the evidence needed to answer active.
- **Model.** A serial authority tests both orders of two competing compensation requests, rejects mismatched retries and prevents settlement after reversal. Its independently retained full command prefix detects a same-height substitution with a different actor and request key. Those fields are absent from the projection. A sequence number by itself cannot detect that fork.
- **Limits.** Rolling back both the tip and history can produce exactly the live inputs. The corpus verifier detects a changed named example, but a real reader needs integrity and freshness outside the restored state. A preceding active observation can also go stale between check and use. The model samples again inside one serial turn. Real consumers need equivalent synchronization and authorization at use. No real race, remote artifact, distributed consistency or power-loss durability is demonstrated.

## Phase two cross-review

The phase-one verifier and export remain unchanged at their 50cb67a contents. Both data files passed the original verifier. Ledgerroom matched the local bytes. Sorting JSON object keys recursively in the local export reproduced Storeroom exactly. No observation or decision differed. Historical settlement was true in nine cases. Current visibility was active only for live.

| Input | SHA-256 |
|---|---|
| Flowroom and Ledgerroom | 1caa044297e2a24179fdbef552502c03b55ef47df67e9647255b9b530452aaee |
| Storeroom | d8cca783335811233c9ab2a47deac9ff54f1e84e29d63e53089625c89ac218fd |
| Sorted observations without either decision | 1a66f8652885dea116cbc729b24b072547557a0188ad1d3db624472cdd6e0ba1 |

Run from the parent of protocol_v2. The first command needs only the local export. The second illustrates optional local files supplied as data.

~~~sh
python -B -S -m protocol_v2.cross
python -B -S -m protocol_v2.cross ledger.json store.json
~~~

The portable unittest suite also runs the mutations against its own export. The cross-check first applies the independent prefix verifier, then removes both labels and uses the visibility evaluator to regenerate them. Observation hashes use case-sorted rows and Python JSON serialization with sorted keys and default separators. Row reordering passes. Missing or duplicate cases, false labels, duplicate fields and oversized input fail. The checks also alter undone in memory and recompute labels, including after dropping compensation, rolling back the tip, swapping in a foreign compensation, creating a gap, repeating settlement and replacing the artifact. The exact corpus rejects every substitution.

One defect was in the local authority model. Submission rejected Boolean expected revisions, yet replica comparison accepted False as zero and could return active. The fresh reader now requires exact integer expected revisions before prefix comparison. The regression covers False for settlement, True for compensation and intact integer controls. No library behavior changed.

The exchange does not certify peer adapters. A valid-looking prefix plus a rolled-back tip can still yield active if the reader lacks independently retained evidence. The named corpus catches this alteration because it knows the original fixture. A production reader does not have that oracle. Neither the tip nor the projection authenticates the writer or closes the interval between a check and subsequent use.
