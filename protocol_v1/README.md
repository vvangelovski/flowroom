# Recovery protocol v1, blind Flowroom host

The durable winner comes first. An artifact writer and an event writer must consume the same authorized operation. A matching local settlement alone is insufficient to display a verified result. See [the expectations recorded before implementation](EXPECT.md) and [the generated projection](export.json). This research directory is outside the distribution. No default library behavior changes.

## Reconstruct locally

Use Linux and CPython 3.12+ with assertions enabled in the pinned workspace. The runner checks the previous input manifest under fwi/ against the staged sources, including Storeroom core and Ledgerroom. No peer reports or exports are inputs. The public replay uses Storeroom 9c536ad and Ledgerroom 2241cb1. All seven source files match the original input hashes. Run on Linux with Git and GNU coreutils.

From the repository root, stage the pinned public sources once per shell. Only preparation requires network access. Keep this directory outside the checkout.

~~~sh
export FLOWROOM_PEERS=$(mktemp -d)
sh fwi/prepare.sh
~~~

~~~sh
set -eu
PYTHONHASHSEED=11 sh protocol_v1/run.sh
PYTHONHASHSEED=37 sh protocol_v1/run.sh
RAYON_NUM_THREADS=1 ruff check --no-cache .
RAYON_NUM_THREADS=1 ruff format --no-cache --check .
MYPYPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger" python -m mypy --strict --cache-dir=/dev/null --follow-imports=silent protocol_v1
~~~

Each run creates disposable stores, executes projection, native and process regressions and regenerates the JSON in memory for byte comparison. Child exit 73 is intentional only at a specified fault cut. Alarm exit 98 and timeouts are failures. Two contenders at most are released through pipes. Neither their schedule nor which revision-two contender wins is predetermined. To obtain another copy without touching the committed projection, run the following.

~~~sh
set -eu
out=$(mktemp)
PYTHONPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger" timeout 20 python -B -S -m protocol_v1.export > "$out"
cmp protocol_v1/export.json "$out"
python -I -S -B protocol_v1/verify.py "$out"
~~~

The verifier runs independently of Flowroom and both peers. For later authorized cross-replay pass local JSON paths as positional arguments to the last command. It accepts unordered cases, rejects duplicate JSON keys, extra or missing fields, wrong fixture contents, type aliases and false labels. It recomputes digests and derives the verdict from equality, prefix order and settlement. It does not import candidate files. The portable negative tests run with python -B -S -m unittest protocol_v1.test_projection.

## One operation

The following example uses the staged integration on a temporary directory. Set PYTHONPATH as in the export command. An authenticated host is responsible for constructing Intent, deciding permissions and supplying monotonic integer seconds. The demonstration authorizes actor A. Operator M is a trusted synthetic supervisor.

~~~python
from pathlib import Path
from tempfile import TemporaryDirectory
from protocol_v1.coordinator import Host
from protocol_v1.integration import Peers
from protocol_v1.model import Intent

with TemporaryDirectory() as folder:
    service = Host(Path(folder) / "db", Peers(), lambda i: i.actor == "A")
    service.install()
    request = Intent()
    receipt = service.admit(request)
    owner = service.claim(request, 1)
    assert service.advance(owner, 1) == "pinned"
    assert service.advance(owner, 2) == "logged"
    assert service.advance(owner, 3) == "done"
    assert service.admit(request) == receipt
    assert service.verdict(request) == "verified"
~~~

Admission returns the immutable authorization receipt. An identical authorized retry performs no publication. A changed operation under the same tenant ID conflicts even for another authorized actor. A changed tenant is a different namespace. Advance is a worker step, not the admission retry interface. The convenience finish helper in export.py drives a bounded demonstration and returns no authorization receipt.

## Boundaries and responsibilities

- workflow.db contains native Flowroom runs and host tables. Admission commits the winning tenant/key/revision and tenant/operation identity with the initial workflow state. Claims are real Flowroom effect leases. Settlement acknowledges that effect. Replay is checked against the authorized facts and expected status.
- anchor.db contains an independent monotonic workflow watermark. The host increments this witness before committing each authority change. A torn update or rollback of just one file blocks further access. This sacrifices availability. There is no automatic watermark reset.
- artifact and event are distinct SQLite files. The injected integration reconstructs Document histories with verified reads and Ledgerroom Event histories with MemoryStore append/read semantics. Only the optional integration imports the peers. SQLite supplies durable storage and uniqueness. Reconstructing ephemeral values for validation does not reissue an external write. No native durable peer backend was tested.
- A dedicated writer.lock file outside SQLite’s locking domain serializes cooperating host calls across these separate commits. A missing lock file blocks retries. Coordination requires a stable local inode, no live file replacements, no bypass writers and trusted database files. It cannot fence an independent remote service. All four databases are separate. No attached databases, shared SQL transaction or distributed commit.
- The projection fence is the immutable winner generation, equal to revision for this sequential protocol. Worker ownership is different. A claim allocates a strictly increasing epoch from the workflow watermark. Each write checks current authorization, owner, lease interval and the sink's previous epoch, and records the exact epoch against a durable permit. Expiry alone rejects a worker at the supplied logical second. Observing a replacement fences an old worker even if it supplies an old second. A sink cannot infer an unobserved higher epoch. Remote deployments need a trusted clock, serialized admission and sink-enforced conditional writes or equivalent fencing. The fixture samples time per call and does not model elapsed time inside a call.

## Recovery decisions

The host commits a permit before each sink write. On a lost reply, matching retained evidence permits progress without another insertion. When the permit survives but the receipt does not, the host cannot distinguish a pre-write exit from receipt loss. It holds the operation. Do not retry with a new operation ID, clear permits, or advance a watermark to make a mismatch disappear. Preserve all files and reconcile approved intent, receipt history and external outcomes with an operator.

Thirteen exit cuts were exercised. Admission, claim, committed artifact, recorded pin, committed event, recorded event, last validation and settlement recovered or remained verified. The torn anchor and the before/inside-write cuts for both sinks stayed blocked through two fresh repair attempts. Competing repairers may see a busy claim or observe completion. The test requires one matching pin and event. A separate admission race selects exactly one of beta and gamma before any second-revision effect.

Cancellation records a local append-only reversal and Flowroom cancellation. An expired lease is reclaimed for the cancellation transaction. After completion, compensate retains completed history and both receipts, appends the reversal and withdraws verification. Neither action proves a remote refund, deletion or release. A repeated matching decision is inert. Different reasons conflict. Ambiguous writes require manual review.

## What the exchange proves

The first four cases come from progressive boundaries. The remaining six use deliberate observation faults in disposable files, including a rival receipt injected after settlement. Only complete verifies. Three intact unsettled prefixes are pending. Six contradictions quarantine. JSON omits actor, authorization, source, full content, worker epoch, permit, rollback witness and reversal state. It cannot authorize repair. A matching projection can coexist with a native hold.

The check-window test deliberately removes the event after the final check. Flowroom still completes. A subsequent verified read quarantines the missing receipt. A read is a sampled observation. Loss after that read, coordinated rollback, compromised authorization, provider behavior, machine power loss and long-running concurrency are outside the evidence. No inference of distributed atomicity or unconditional convergence.
