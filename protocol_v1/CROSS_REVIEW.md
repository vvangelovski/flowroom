# Phase two cross-review

The phase-one validator at 6997037 accepted both peer files. The three arrays have different raw hashes. After removing verdicts, sorting by case and encoding with sorted keys and compact separators, all three are identical. There were no missing cases, extra fields or verdict disagreements. Only complete verified. The three unsettled prefixes were pending and the six contradictions quarantined.

| Data | SHA-256 |
|---|---|
| Flowroom | 978afdfa7d9e37943613cca4ac94428b5982eb6a9b45df6fe74467e799f16136 |
| Ledgerroom | 81b81e8ccefec444bf77ce9a6d49ca28cb259e52b0974bf8e3913bcdc233a612 |
| Storeroom | 7eac5ed725e705825c0306a8eb06fc7207c219eb77ab8e8c9da5663643295300 |
| Common normalized data without labels | c74d5aeec50576435d3bf601fa00e91ce2aff3de1e7bdb97f91608cd8bee47fb |

## Reproduce

From the pinned Linux workspace with CPython 3.12+ and assertions enabled, read both files only as JSON. The portable checks need no staged imports. The native tests and run.sh require the pinned optional sources described in README.md.

From the repository root, stage the pinned public sources once per shell. Only preparation requires network access. Keep this directory outside the checkout.

~~~sh
export FLOWROOM_PEERS=$(mktemp -d)
sh fwi/prepare.sh
~~~

~~~sh
set -eu
timeout 5 python -I -S -B protocol_v1/verify.py protocol_v1/peers/ledger.json protocol_v1/peers/store.json
timeout 8 python -S -B -m protocol_v1.cross
PYTHONPATH="$FLOWROOM_PEERS/fwi-store:$FLOWROOM_PEERS/fwi-ledger" timeout 10 python -B -S -m unittest protocol_v1.native_review
PYTHONHASHSEED=11 sh protocol_v1/run.sh
PYTHONHASHSEED=37 sh protocol_v1/run.sh
git diff --exit-code -- protocol_v1/verify.py protocol_v1/export.json
~~~

cross.py recomputes the three byte digests and derives the longest matching receipt prefix before comparing the submitted labels. It shares the frozen duplicate-key parser and separately calls the original verifier. The two decision rules agree for all 96 combinations of three allowed intents, four artifact choices, four event choices and two settlement flags. The extra combinations test the decision rule outside the exact ten-case exchange.

Each in-memory mutation series changes every identity field in each complete receipt, drops or nulls receipts, exchanges each receipt with split and recalculates labels, omits cases, flips labels, duplicates cases and JSON keys, injects NaN and reaches the excluded 64 KiB boundary. All these altered corpora were rejected. Reordering cases and swapping identical receipts correctly passed. This is bounded coverage. Receipt equality cannot tell which sink produced a value.

## Native counterexamples and changes

Only the optional Flowroom research host was challenged with SQL damage. No peer adapter was executed from the exchange.

- A retained reversal followed by a stale winner phase of done restored verified visibility. The host now checks reversal presence and binding against the phase before returning a status. This matters even with an intact completed Flowroom history.
- Prefixing a second actor field in the persisted event JSON was accepted because decoding kept the final value. Text and null content instead raised AttributeError. The host now requires the original canonical byte representation before invoking Event. This is a rule of this adapter, which always wrote those bytes.
- SQLite REAL 1.0 in the winner revision and floating-point copies of winner and permit epochs compared equal to integers. Native validation now requires integer storage for these values and the lease deadline. The sink checks also reject malformed row types. Existing valid files require no conversion. Hold inconsistent records for operator review. Do not silently cast, canonicalize or erase the reversal.

The unchanged exchange cannot represent a reversal. In test_reversal_survives_stale_phase, before any SQL damage, the compensated operation retains its completed workflow and matching pins. The portable rule returns verified while the native decision is quarantine. The projection omits actor, authorization, generation, permit, raw event bytes, compensation and rollback witness. Consequently, portable agreement cannot authorize a repair or establish native interoperability. A future exchange could separately carry a disposition and authenticated evidence references. Do not add these to the v1 envelope.

A local advisory lock still assumes cooperating writers, a stable inode and trusted clock. Independent receipts can disappear after validation. A coordinated rollback or fabricated consistent history needs an external witness. Process exits and paired contenders do not prove physical durability or distributed atomicity.
