# Serial worker checks

Before execution, assume a single run, one effect with two attempts, two successive generations of one slot, integer seconds and a two-second lease. Start at revision 1. Only a successful claim, fresh settlement or manual retry advances the case. Lease ownership ends at the deadline. Draining blocks new claims while allowing a live settlement. A replacement fences the old worker. Once a slot is stopped, calling run again should perform zero work and leave any replacement generation intact. A heartbeat represents the latest poll within a generation, including when a duplicate settlement is retried with its original timestamp. Test an earlier timestamp after a newer pulse. A rejected finish must roll its heartbeat back.

Compare named traces of at most 14 steps, reopening SQLite after every step. Replay must match the current snapshot. A repeated outcome returns its original revision while the assignment remains current. Opposite outcomes conflict. First failure delays one second, second blocks. An operator retry resets the budget. Reclaim changes lease, preserving the receiver identity. Exclude real scheduling, concurrent execution and power loss.

For authorization, one finance seat, two regular members and a substitute eligible on [2,4). A delegation to the substitute retains ownership on expiry. Reject a return cycle before expiry, a vote and delegation retry at expiry, and an owner's vote after revocation. A supervisor release permits reassignment. Compare each reopened owner and revision. No role changes inferred from worker membership.

## Reproduce from the repository root

Use Python 3.12 or later. Each trace starts in its own temporary database. The shutdown probe substitutes inline map for the executor. The independent model imports only the standard library. The adapter checks operation outcomes, beat, drain flag, revision, status, due time, lease and replay. Authorization compares a fixed table of decisions with retained ownership and revisions.

~~~sh
python -B -S -m unittest -v tests.test_serial_workers tests.test_fleet_durability tests.test_review_lineage tests.test_settlement_tokens
python -B -S reference.py --check
python -m mypy --strict --cache-dir=/dev/null --follow-imports=silent flowroom/fleet.py flowroom/access.py flowroom/review.py flowroom/store.py hardening/model.py tests/test_serial_workers.py
~~~

Ten worker schedules cover 51 actions. The smallest backward heartbeat is pulse at 5 followed by pulse at 3. The settlement variant claims at 1, acknowledges at 2, pulses at 5, then repeats the acknowledgement at 2. A stopped service sharing a name with a live worker must leave the latter able to finish. Separate controls intentionally supersede it, and reject a stale acknowledgement. The model uses the first and most recent job handles only. These finite schedules do not establish fairness, exhaustive coverage or exactly-once delivery.

The eleven authorization steps and a malformed first event are separate checks. No threads or PostgreSQL are involved. The typing command reports diagnostics only for the listed files. Dynamic job data, provider instrumentation and command payloads retain dynamic types.
