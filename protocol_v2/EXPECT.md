# Blind v2 expectations before implementation

One east operation r1, revision 1, pin alpha. Settlement at sequence one is an immutable historical fact. A later bad entry cannot change whether that first settlement matched. The independent current decision uses an authenticated ordered stream and separately obtained latest sequence. No result grants authority to write.

| Case | Historical | Current | Reason |
|---|---|---|---|
| live | true | active | matching artifact and complete sequence one |
| undone | true | reversed | exact compensation at two |
| removed | true | reversed | compensation survives artifact removal |
| rollback | true | unknown | trusted two exceeds observed one |
| unavailable | true | unknown | latest sequence unavailable |
| missing | true | unknown | unreversed settlement lacks artifact |
| replaced | true | conflict | beta differs from alpha |
| foreign | true | conflict | west cannot reverse east |
| gap | true | conflict | compensation three skips two |
| absent | false | unknown | no settlement |

Additional assumptions for controls beyond these ten inputs. Malformed ordering or a conflicting artifact takes precedence over completeness. A tip behind a longer history is contradictory. An absent tip or valid short prefix cannot establish current reversal or activity. Booleans and floats are invalid integer aliases. Compensation may follow settlement once. A duplicated stored entry is malformed. An exact operation retry must return its original result without appending or making a reversed operation live. A new settlement after compensation must fail.

Use a tiny serial model with at most two writers and two real transitions. Simulate restore by reading a prior prefix. A separately retained tip should expose omitted compensation. A simultaneous rollback of both inputs can mimic live. A same-height substitution that looks legitimate in isolation should fool a height-only reader but fail against an independent content commitment. A check followed by compensation must not authorize later use of the stale observation. Test an independently authorized, serialized recheck. No claims about real concurrency, cryptographic trust, power loss or linearizable reads across services.

Native control where available: use one Flowroom effect with undo, settle, cancel and finish undo. Reopen SQLite, replay the original delivery receipt, and expect cancelled state with no further claim. Compare with successful settlement before cancellation. The v2 sequence excludes internal claims. Artifact bytes, the trusted tip and the projection mapping belong to the host. Peer inputs are excluded in this portable round. Reject missing, extra, duplicate or altered corpus rows even when their labels were recomputed.
