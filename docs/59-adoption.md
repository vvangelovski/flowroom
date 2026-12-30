# Adopt one workflow at a time

Start with a reversible pilot. In maintenance, preserve the rule that a technician cannot sign off their own work. In procurement, preserve the original currency and approval threshold with the request. A new exchange rate must never rewrite the reason for an old decision.

## Inventory the old implementation

| Existing application | Capture before porting | Flowroom destination |
|---|---|---|
| Django status field and transition method | Prior state, actor, version and transaction boundary | [Explicit gates](01-graphs.md) and [Django cases](54-django.md) |
| Django signals or asynchronous jobs | Stable business key, retries, side effects | [Delivery](16-delivery.md) or [local atomic actions](55-actions.md) |
| Viewflow process and task records | Process ID, active node keys, owners, split branches, completion order | [Joins](10-joins.md) and [case inspection](44-case.md) |
| Viewflow views and assignments | Permission decisions, forms, rejected posts, reassignment history | Host UI and authorization plus [workforce rules](15-workforce.md) |

There is no general Viewflow database importer. Keep the original history readable. For a first migration, let existing cases drain on the old engine. Send only new cases in one team to the pilot. Maintain a unique routing record so a retry always reaches the same engine.

## Run both definitions without duplicating work

1. Export sanitized scenario fixtures with the original facts, logical times and actor IDs. Record expected pending tasks, decisions and the intended external requests at each step.
2. Translate each legacy command explicitly. Execute against an isolated store with a fake delivery sink. Compare normalized outcomes, including refusals. An approved order with a different approver is a mismatch.
3. Test two tabs submitting one vote, a reviewer losing access mid-case, rejection after a partial vote, a worker dying after dispatch and a late callback. [Failure exercises](56-failures.md) give starting points.
4. For subsequent Flowroom versions, run `flowroom diff v1.json v2.json`. The command compares top-level stages and suggests renames. It does not inspect live cases. Check nested paths and business rules separately. Use [historical replay](52-replay.md) and [canary upgrades](39-canary.md) before changing a running instance.

## Stop or expand

Pause routing on any duplicate external request, missing receipt, permission mismatch or unexplained change of owner. Keep the original system authoritative for its own cases. Reconcile external requests by idempotency key before retrying. To roll back the pilot, route new work to the old engine and drain or explicitly migrate open pilot cases. Restoring a database cannot undo a purchase order already sent.
