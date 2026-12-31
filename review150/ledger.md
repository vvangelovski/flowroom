# Preparation review

ID | Evidence and outcome | Limit | Next action
---|---|---|---
F001 | Procurement inspect_model reached 1000 states truncated, progress inconclusive (648874c CLI exit 1)|Cycles or budget unresolved|Partition by high and confirmed
F002 | Maintenance inspect_model 1000 truncated, compensation proven, deadline violated, progress inconclusive|Same bound|Inspect routine before escalation
F003 | Review.test_graph rejects disconnected b as unreachable|Two nodes|Check nested paths
F004 | test_graph rejects delay self-loop without end|Structural only|Keep exit validation
F005 | test_graph accepts blocking vote loop and cannot prove progress|Six-state cap|Model eventual exit assumption
F006 | test_graph capacity 1 for two roles sharing A|Static roster|Add independent voter
F007 | test_witness reports violated deadline on sign|No SLA specified|Choose timeout policy
F008 | test_graph missing undo violates compensation, worker.work_once indexes handlers by name|No runtime handler proof|Validate registry before serving
F009 | test_witness limit 1 truncates|Partial search|Propagate truncated flag
F010 | test_witness minimize retains urgent alone|Greedy facts only|Check longer traces separately
F011 | test_witness mandatory sign control proven|Linear graph|Extend exception controls
F012 | test_witness catches urgent bypass|One boolean|Add nested choices
F013 | test_witness starts reduced facts to completed|Zero-command bypass|Replay multi-command scenario later
F014 | test_witness exercises both urgent outcomes|Branch observations only|Map larger sample exits
F015 | test_witness repeated reports equal|One interpreter|Check cross-version order
F016 | test_invariants starts running panel revision 1|High maintenance|Repeat for embedded runs
F017 | test_join completed pair rejects cancel|One command|Check replay receipts separately
F018 | test_invariants rejects sign before panel and negative clock|Two invalid orders|Exercise same-clock operations
F019 | test_invariants identical vote returns prior result|Single transaction retry|Reopen and repeat
F020 | test_invariants actor change on same key conflicts|Actor field only|Vary payload fields
F021 | test_invariants first vote moves 1 to 2|Short trace|Compare journal revision chain
F022 | test_invariants fresh key expected 1 rejected after vote|Sequential|Check contention after signoff
F023 | test_join two delayed children complete at tick 2|Equal deadlines|Stagger child deadlines
F024 | test_invariants high panel vs routine exclusive|Single selector|Add compound routes
F025 | test_join cancel removes both pending children|No undo|Check compensation dependencies
F026 | test_invariants actor a cannot occupy quality after audit|Exact identity|Canonicalize aliases
F027 | test_join rejects tick 1 accepts 2, test_invariants escalates at 86400|Integer UTC|Check delayed delivery
F028 | test_invariants original list mutation leaves snapshot unchanged|JSON list|Check nested export edits
F029 | test_invariants two records replay to vote state|Healthy log|Test incomplete sequence
F030 | test_invariants y unchanged after x vote|Separate IDs same store|Scope by tenant at host
F031 | test_delivery failed pipeline retains revision 1|Rollback proxy, no crash|Inject process exit after signoff
F032 | test_delivery reopens committed approval with pending notification|No real receiver|Use durable receiver token
F033 | test_delivery same key after reopen returns same vote|Exact payload|Reject altered redelivery
F034 | test_delivery cancelled timer skipped by sweep|One deadline|Check concurrent cancel later
F035 | test_delivery stale second vote rolls back first and leaves no claim|Single batch|Include separate business row
F036 | test_delivery open timer survives reopen and sweeps at 2|Clean close|Drill abrupt shutdown later
F037 | 7ded979 Boundaries.test_second_connection_cannot_take_live_claim excludes peer|Serial|Use staged race later
F038 | 7ded979 test_restart_after_delivery reclaims at 2|Injected clock|Check renewal edges
F039 | 7ded979 test_restart_after_delivery rejects stale settle|Old lease only|Exercise stale failure too
F040 | test_delivery one failed attempt blocks and removes claim|Limit one|Check multiple retries
F041 | test_delivery missing notify handler raises KeyError|Synthetic poison|Alert on blocked and document redrive
F042 | test_archive truncated final event rejected as incomplete|Trusted header|Check external manifest
F043 | test_archive opposite branch checkpoint conflicts|Same revision|Preserve source identity
F044 | test_archive second import rejected and history unchanged|Empty destination initially|Use isolated restore target
F045 | test_delivery replay preserves pending notification, restart test sees stable token|No exactly-once receiver proof|Persist downstream deduplication
F046 | python -S import flowroom left django unloaded|One interpreter|Retain core-only CI
F047 | django_demo.py setup and migration passed|Minimal installed apps|Test host app registry
F048 | call_command check zero issues and declared_workflow invalid E001|Explicit registration|Register workflows during ready
F049 | makemigrations flowroom check dry-run no changes|Django 5.2.20|Test supported matrix
F050 | django_probe blank Actor.name fails full_clean|Explicit validation|Validate host form before save
F051 | 648874c comparison first-vote rollback verified for Flowroom|SQLite visibility|Test database locks later
F052 | django_probe inner rollback retained only kept|One nested block|Add deeper host transaction
F053 | django_probe callbacks empty before commit then 1,3|In-process only|Use outbox for critical work
F054 | model_flow.start uses default atomic and manager, no alias parameter|Cross-alias guarantee absent|Require co-location or design explicit using contract
F055 | django_checks declared_workflow finance filter matched one|Synthetic admin|Pre-scope admin queryset
F056 | Workflow.cases scopes definition and optional assignment seat|No tenant predicate|Intersect authorized IDs
F057 | model_flow.start reloads current by pk before when|Source review, lock semantics unknown|Mutate DB before starting stale object
F058 | django_checks declared_rollback retained ok after raised action|Database effects only|Isolate external sends
F059 | django_probe aware datetime rejected and integer 0 accepted|UTC seconds only|Convert aware host values
F060 | django_demo verify raises CommandError for Onboard|Non-proven definition|Surface rule diagnostics to operator
F061 | test_roles requester B gets no finance queue|Team only|Enforce on all entrypoints
F062 | test_roles assign A delegate to C then A succeeds|Direct handoffs|Require reason per hop
F063 | test_roles return to previous owner allowed, graph checks immediate identity|No chain-cycle policy|Reject repeated owners in host if needed
F064 | test_roles D visible at 1 absent at end 3|Cover expiry does not release ownership|Rebuild desk and explicitly release
F065 | Team.queue iterates all seat inboxes without tenant input|Tenant isolation external|Filter reads and writes by trusted tenant
F066 | test_roles A loses buyer eligibility after finance vote|Team.separate enabled|Test host bypass prevention
F067 | test_roles supervisor release reason present in history|No external audit sink|Archive actor and reason
F068 | test_escalate old seat disappears, new supervisor appears|Roster rebuilt after tick|Reauthorize immediately before vote
F069 | test_revoked_panel_member rerun rejects next vote after revocation|Mutable policy outside transaction|Lock policy with case
F070 | Team.candidates reads groups and covers without active flag|Host owns inactivity|Remove inactive users from both
F071 | test_escalate new supervisor B eligible|Does not transfer existing ownership|Release stale assignments explicitly
F072 | test_invariants duplicate identity rejected across seats|Raw strings|Normalize stable subject IDs
F073 | test_roles empty actor denied|Roster excludes empty string|Reject anonymous host requests
F074 | test_revoked_panel_member prior key also denied|Desk path only|Check every receipt endpoint
F075 | test_roles denied empty vote leaves history at five|Denied requests absent|Add separate host denial log
F076 | storage.restore requires format 1, expand recognizes !1|No prior release fixtures|Request authentic archives and decoder versions
F077 | test_versions future action rejected|Command boundary only|Quarantine unrecognized imported events
F078 | test_new_version_during_panel rerun keeps v1 for active repair|Registration only|Pin definitions in retention plan
F079 | docs/14 executed preserves finance and original deadline|One live vote|Recheck voter authority
F080 | docs/14 review renamed panel with replay|Same branch|Compare inbox ownership
F081 | test_versions missing old a in target rejected|No removal policy|Drain retired stages
F082 | Upgrade rejects duplicate source in test_versions|No one-to-many live token conversion|Use future routing after existing wait
F083 | Upgrade.convert requires new not in active|No simultaneous token merge|Reach join before migration
F084 | test_versions absent rename fails preview|Same-name defaults remain|Review implicit matches
F085 | docs/14 omitted vote disposition conflicts|Vote-bearing stages only|Specify preserve or reset per seat
F086 | docs/14 reverse as v3 restored review, test_versions rejects downgrade|Effects remain|Plan compensations separately
F087 | test_archive histories equal after format 1 restore|Synthetic two-event log|Compare external manifests
F088 | test_versions two replays equal after rejected commands|Same binary|Cross-check old runtime later
F089 | test_versions earlier cancel and migration rejected|Integer clock|Check equal timestamp policy
F090 | docs/14 dry batch reports missing row without mutating P1|No future locks|Retain revision checks
F091 | Observed Django 5.2.20 Plain.advance updates step and JSON votes under atomic|No built-in workflow claim|Review host constraints
F092 | Observed django-viewflow 2.5.2 Approval If and Handle with Process and Task|Two handles emulate panel|Assess native human assignment separately
F093 | Documented [django-fsm-2 4.3.0](https://pypi.org/project/django-fsm-2/4.3.0/) decorated transitions then model save|Not executed or inferred from django-fsm dependency|Design explicit atomic wrapper
F094 | Documented [SpiffWorkflow 3.2.0](https://pypi.org/project/SpiffWorkflow/3.2.0/) BPMN parsing and timer events|Persistence parity unknown|Isolate one model from bpmn_lab without timing
F095 | Documented [Temporal Python 1.11.0](https://pypi.org/project/temporalio/1.11.0/) workflow and activity registration, replay topic|No service or recovery evidence|Review deterministic replay contract separately
F096 | Documented [Camunda 8.7 job workers](https://docs.camunda.io/docs/8.7/components/concepts/job-workers/) at-least-once delivery after timeout requires idempotence|No broker run|Compare receiver deduplication
F097 | sqlite.jsonl rows 1–6 maintenance matched routine and safety/audit panel|Ends at manager|Extend through reservation by agreement
F098 | sqlite.jsonl rows 7–12 procurement matched finance or director/finance then buyer|No rejection|Define shared rejection oracle
F099 | adapters.py Plain branches directly, Flowroom builds graph and sends revision, Viewflow loads task and runs handle|Different responsibilities|Compare equivalent change requests
F100 | exercise rolls back workflow and journal then retries all 12|SQLite only, no cross-resource atomicity|Inspect isolation separately
F101 | test_delivery durable pending effect and Camunda documented redelivery both require receiver care|Other adapters lack recovery probe|Define crash cut points
F102 | docs/14 explicit vote policy observed only for Flowroom|Other engines unknown|Collect version-specific migration contracts
F103 | test_witness shows Flowroom bypass counterexample|No competing verifier measured|Compare same required-stage property
F104 | comparison runner configures Django once, standalone graph tests need no settings|No developer study|Record setup prerequisites per adapter
F105 | docs/61 and requirements-comparison.txt reproduce 12 rows, SHA256 in review150/trace.sha256|Direct pins plus documented transitives|Retain artifact digest per environment
F106 | apps maintenance quality completes revision 2 and replays|First eligible only|Add timeout
F107 | apps procurement finance and audit complete revision 3|No buyer step|Compare full fixture
F108 | apps leave manager completes revision 2|No calendar|Add leave cover
F109 | apps invoice controller then accounts completes revision 3|No amount threshold|Add high-value branch
F110 | apps onboarding hr and it complete revision 3|No external provisioning|Use idempotent handlers
F111 | apps incident backup completes revision 2|No paging|Model escalation delay
F112 | apps change security and owner satisfy two of three|No rollout|Add change window
F113 | apps returns warehouse completes revision 2|No refund|Authorize payment separately
F114 | apps expense manager then finance complete revision 3|Synthetic actors|Exclude requester
F115 | apps document legal then editor complete revision 3|No document hash|Bind approval to immutable revision
F116 | apps invalid dangling target rejected|Single bad edge|Add malformed selectors
F117 | apps Conflict localizes review source|Missing target name absent|Propose including destination
F118 | Flow.start and Store.send annotate integer now and Snapshot return|Dynamic facts and verify options untyped|Use TypedFlow or typed application wrapper
F119 | python -S apps and import check exclude Django Viewflow psycopg|Current runtime|Keep dependency-free matrix
F120 | CLI check on {"bad":1} exits 2 with JSON Invalid definition|No offending field|Propose path-aware diagnostics
F121 | examples.tsv indexes 401 fenced blocks and 38 inline command lines at 648874c|Manual scope root and docs, excludes generated duplicates|Refresh on doc edits
F122 | README quick start executed one block|Studio steps deferred|Check browser separately
F123 | python -S tutorial.py assertions passed|Standalone policy only|Keep tutorial smoke test
F124 | docs/06 installed init check simulate inbox history replay tick succeeded for PO-42|Synthetic scenario replaces browser download|Test Studio export later
F125 | docs/35 and 37 seven blocks each passed|Bounded only|Preserve failing witness
F126 | docs/05 54 55 all 27 blocks passed|SQLite Django 5.2.20|Test supported versions
F127 | docs/03 four blocks passed including exact sweep boundary|Logical clock|Keep worker lag separate
F128 | docs/13 eight and 52 ten blocks passed|Synthetic histories|Replay migrated fixtures later
F129 | docs/14 eight and 53 ten blocks passed|No deployment|Review approvals before applying
F130 | docs/03 work_once retry passed, docs/42 deferred|No thread exercise|Use full docs run after approval
F131 | docs/20 lists admin_filter signature only, django_checks declared_workflow passed|No runnable manual admin block|Add host-scoped example after review
F132 | make_guide.py output byte-identical to checked-in handbook|Markdown 3.11.5 only|Rebuild after chapter edits
F133 | docs/19 eight blocks passed, see review150/README migration notes|No actual service conversion|Test sanitized shadow export
F134 | review150/README maps CLI, lease and authorization symptoms to checks|No operational drill|Validate with operator
F135 | examples.tsv 307 chapter passes, 47 Python deferred, 15 shell syntax, 32 reference|Chapter groups share state|Run approved missing groups separately
F136 | Cached 648874c wheel 55 entries, all 46 package Python files and assets match checkout|Wheel predates review-only changes|Rebuild from final sdist before release
F137 | check_sdist detected five missing comparison files, f6c23b2 fixed MANIFEST, offline rerun matched 72 required files|Selective content check|Build wheel from sdist later
F138 | Cached METADATA 2.4 flowroom 0.1.0a1 Python >=3.12 and CLI points to flowroom.cli:main|Metadata inspection|Recheck final candidate
F139 | Wheel MIT expression and bundled LICENSE bytes match source|No legal review|Review third-party distribution terms separately
F140 | Wheel only conditional Django >=5.2 and psycopg binary >=3.2 below 4|Viewflow lab external|Keep optional dependency checks isolated
F141 | 52 explicit re-exports resolve and reference.py --check passed|Runtime availability only|Diff signatures on supported minors
F142 | Wheel and sdist include flowroom/py.typed|Marker does not imply full hints|Run type checks after approval
F143 | Current CPython 3.13.18 passed, CI lists 3.12 through 3.15|No matrix run|Verify each interpreter independently
F144 | Django 5.2.20 probe and 27 chapter blocks passed|Other supported releases unknown|Test upper supported versions
F145 | CI quality runs full verification and wheel smoke, lacks comparison and sdist content probes|Static workflow review|Add optional isolated source check proposal
F146 | CHANGELOG alpha matches metadata and Django action examples, M56 external lab unavailable|Historical claims unaudited|Link archived inputs before release
F147 | docs/61 and F001–002 retain truncated progress, missing deadlines and partial parity|No production validation|Resolve policy and review missing scenarios
F148 | Ruff 0.17.8 check and format clean after import sorting, 15 core and 3 Django tests passed|Focused serial selection|Run wider matrix only after approval
F149 | docs/61 eight shell blocks syntax checked with capture and seal, paired needs M30 and M55|Deferred experiments unexecuted|Authorize groups separately on dedicated resources
F150 | ledger and checklist enumerate F001 through F150 in order, see result150.md for hashes|Evidence includes gaps and documented claims|Retain open risks before signoff
