# Public API index

Generated from the supplied Python source. Run `python -S reference.py --check` to detect drift. Data classes list public input fields. Inherited methods appear on the base class. Internal helpers are omitted.

## flowroom.access

```text
class Desk
    store: Store
    allowed: Callable[[str, str, str, str, str], bool]
    check(self, actor: str, action: str, run: str, path: str, seat: str) -> None
    inbox(self, actor: str, seat: str, *, limit: int=100) -> list[tuple[str, str, int | None]]
    act(self, run: str, action: str, *, actor: str, path: str, seat: str, key: str, expected: int, now: int, authorize_at: int | None=None, **kwargs: Any) -> Snapshot
    bulk(self, commands: Iterable[Mapping[str, Any]]) -> Iterator[tuple[str, Snapshot | ValueError | PermissionError]]
```

## flowroom.analysis

```text
class Finding
    code: str
    path: str
    message: str
    evidence: str
    scenario: dict | None = None
class Analysis
    states: int
    completed: int
    truncated: bool
    findings: tuple[Finding, ...]
    visits: dict
    check(self, *codes: str)
capacity(options)
analyze(flow: Flow, *, cases=({},), required=(), team=None, now=0, limit=2000, depth=80, failures=False, upgrade=None, _visit=None) -> Analysis
```

## flowroom.api

```text
all_of(*roles: str) -> Signoffs
class Workflow
    policy: Router[F, R]
    approvals: Mapping[R, Signoffs]
    version: int
    plan(cls, facts: F) -> Plan[R]
    required(cls, facts: F) -> Signoffs
    snapshot(cls) -> dict
class Impact
    before: Signoffs
    after: Signoffs
    reset: tuple[tuple[str, str], ...]
    added(self) -> Signoffs
    removed(self) -> Signoffs
    explain(self) -> str
compare(old: type[Workflow[F, R]], new: type[Workflow[F, R]], facts: F, *, votes: Mapping[str, str] | None=None) -> Impact
```

## flowroom.asyncio

```text
class AsyncStore
    __init__(self, factory=Store, *args, **kwargs)
    async start(self, *args, **kwargs)
    async send(self, *args, **kwargs)
    async get(self, run)
    async replay(self, run)
    async inbox(self, seat, *, limit=100)
    async work_once(self, handlers, *, clock=time, lease=60, heartbeat=None)
```

## flowroom.bpmn

```text
export_bpmn(flow: Flow) -> str
load_bpmn(xml: str, *, version=None) -> Flow
```

## flowroom.cli

```text
simulate(payload)
comparison(before, after)
audit(payload)
main(args=None)
```

## flowroom.deployment

```text
class Capability
    name: str
    lane: str
    versions: frozenset[tuple[str, int]]
    handlers: frozenset[str]
    clock: int
    draining: bool = False
preflight(workers, routes: dict[str, list[Flow]], *, now: int, tolerance: int=2, replicas: int=1) -> dict
reconnect(factory: Callable, operation: Callable[..., T], *, transient: tuple[type[Exception], ...]=(ConnectionError,), attempts: int=3) -> T
```

## flowroom.design

```text
class Checks
    flow: Flow
    rules: tuple[Property, ...] = ()
    requires(self, path: str) -> Checks
    forbids_self_approval(self) -> Checks
    requires_compensation(self) -> Checks
    requires_deadlines(self) -> Checks
    completes(self) -> Checks
    limits_duration(self, *, days: int=0, seconds: int=0) -> Checks
    explore(self, **options)
class Compiled
    __init__(self, flow: Flow, *, cache_size: int=0)
    start(self, *, now: int=0, **facts)
    clear(self)
    after_votes(self, path: str, completed: set[str]) -> str
    apply(self, snapshot, action, **kwargs)
class Replay
    checked: int
    changes: tuple[Delta, ...]
    assert_no_approval_regressions(self)
class Comparison
    source: Flow
    target: Flow
    changed(self)
    replay(self, store, runs) -> Replay
minimize(flow, verdict, **options)
```

## flowroom.dispatch

```text
class Dispatch
    store: Store
    lane: str = 'default'
    route(self, run: str, *, priority: int=0) -> None
    publish(self, run, flow, *, priority=0, **facts)
    pulse(self, worker: str, now: int) -> None
    stale(self, before: int)
    blocked(self)
    claim(self, now: int, *, lease: int=60, limit: int=64) -> dict[str, Any] | None
    work(self, worker, handlers, *, clock=time, lease=60, jitter=0)
pool(factory, handlers, *, lane='default', workers=4, stop, on_error, idle=1, prefix='worker', **options)
```

## flowroom.django

```text
inbox(seat)
start(run, flow, *, actor, now, **facts)
send(run, action, *, actor, authorize, key, expected, now, target=None, **args)
desk_urls(*, authorize, identity, clock)
class DjangoWorkflow
    model: type[models.Model]
    seats: tuple[str, ...]
    build(cls)
    start(cls, obj: models.Model, *, actor, now)
```

## flowroom.fleet

```text
class Fleet
    __init__(self, store: Store, *, install: bool=True) -> None
    assign(self, run: str, tenant: str) -> None
    join(self, name: str, now: int) -> tuple[str, str]
    pulse(self, member: tuple[str, str], now: int) -> tuple[int] | None
    drain(self, name: str) -> None
    members(self) -> list[tuple[str, int, int]]
    claim(self, member: tuple[str, str], handlers: Container[str], now: int, *, lane: str='default', lease: int=60, versions: Container[tuple[str, int]] | None=None, per_flow: int=8, per_tenant: int=4) -> dict[str, Any] | None
    finish(self, member: tuple[str, str], job: Mapping[str, Any], *, now: int, success: bool) -> Snapshot
class Worker
    __init__(self, factory: Callable[[], Store], handlers: Mapping[str, Callable[[str, int], object]], *, name: str='worker', concurrency: int=1, queues: Sequence[str]=('default',), clock: Callable[[], float]=time, tracer: Any=None, meter: Any=None, **limits: Any) -> None
    stop(self) -> None
    run(self, *, once: bool=False, idle: float=1, on_error: Callable[[Exception], object] | None=None) -> int
```

## flowroom.graph

```text
class Conflict
task(stage: Stage, then: str, *, timeout: int | None=None, expired: str | None=None) -> dict
wait(event: str, then: str, *, timeout: int | None=None, expired: str | None=None) -> dict
choose(field: str, yes: str, no: str) -> dict
delay(seconds: int, then: str) -> dict
effect(name: str, then: str, *, undo: str | None=None, attempts: int=3) -> dict
parallel(*, then: str, **branches) -> dict
join(*, then: str, need: int | None=None, enabled_by: str | None=None, **branches) -> dict
instances(stage: Stage, count: int, then: str, *, complete: int | None=None, sequential: bool=False) -> dict
call(child, then: str) -> dict
end() -> dict
events(*, timeout=None, expired=None, **routes)
class Snapshot
    data(self)
    pending(self)
    revision(self)
    status(self)
    due(self)
    diff(self, other)
    explain(self)
class Flow
    __init__(self, name: str, version: int, start: str, **nodes)
    load(cls, document: dict[str, object]) -> 'Flow'
    document(self)
    start(self, *, now: int=0, **facts) -> Snapshot
    apply(self, snapshot: Snapshot, action: str, *, now: int, path: str='', **args) -> Snapshot
    preview(self, snapshot: Snapshot, target, path: str)
    migrate(self, snapshot: Snapshot, target: 'Flow', path: str, *, now: int, reason: str) -> Snapshot
    upgrade_to(self, target)
    compile(self, *, cache_size: int=0)
    compare(self, other)
    verify(self, properties=None, **options)
    analyze(self, **options)
    explore(self, **options)
    compatibility(self)
    to_bpmn(self)
    from_bpmn(cls, xml)
    after_votes(self, path: str, completed: set[str]) -> str
    begin_many(self, records, *, now=0, workers=1, chunk_size=256)
    topology(self)
```

## flowroom.history

```text
class Sandbox
    flow: Flow
    state: Snapshot
    simulate(self, *, approver: str, seat: str, path: str, now=None) -> Sandbox
    send(self, action: str, **args) -> Sandbox
class Case
    store: Store
    run: str
    at(self, *, revision: int) -> Snapshot
    explain(self, revision: int | None=None) -> str
    why_not(self, action: str, *, revision: int | None=None, **args) -> str | None
    fork(self, revision: int | None=None) -> Sandbox
    timeline(self, after: int=0, limit: int=100)
    verify(self, checkpoint: Snapshot) -> Snapshot
```

## flowroom.inspectors

```text
inspect_model(doc)
describe(flow)
```

## flowroom.model_flow

```text
class Approval
    seats: tuple[str, ...]
    when: Callable | None
approval(*seats: str, when=None) -> Approval
class Action
    handler: Callable
action(handler: Callable) -> Action
class ModelCase
    workflow: type[Workflow]
    key: str
    state: Snapshot
    explain(self) -> str
    approve(self, *, actor: str, seat: str, key: str, now: int) -> ModelCase
    execute(self, *, actor: str, now: int, key: str) -> ModelCase
class Workflow
    model: ClassVar[type[models.Model]]
    version: ClassVar[int] = 1
    authorize(actor, row, request) -> bool
    steps(cls)
    build(cls) -> Flow
    start(cls, obj: T, *, actor: str, now: int) -> ModelCase
    cases(cls, *, seat: str | None=None)
    resume(cls, obj: T) -> ModelCase
    check(cls, **kwargs)
    register_checks(cls)
    admin_filter(cls)
```

## flowroom.notation

```text
layout(xml: str) -> dict
diagram(flow: Flow, positions: dict, routes=None) -> str
compatibility(xml: str) -> dict
waypoints(xml: str) -> dict
```

## flowroom.operations

```text
dashboard(store, *, now: int, stale: int=60) -> dict
read_only(path, *, now: int) -> dict
observe(store, *, now: int, meter, tracer)
```

## flowroom.people

```text
class Calendar
    zone: str = 'UTC'
    opens: int = 9
    closes: int = 17
    holidays: frozenset[date] = frozenset()
    windows(self, start: int, *, days: int=366) -> list[list[int]]
    due(self, start: int, *, hours: int) -> int
class Cover
    seat: str
    member: str
    substitute: str
    start: int
    end: int
class Team
    groups: dict[str, frozenset[str]]
    supervisors: frozenset[str] = frozenset()
    covers: tuple[Cover, ...] = ()
    exclude: tuple[str, ...] = ('requester',)
    separate: bool = True
    candidates(self, seat: str, now: int) -> set[str]
    desk(self, store, *, now: int) -> Desk
    queue(self, store, actor: str, *, now: int)
    recommend(self, store, run: str, path: str, seat: str, *, now: int, loads: dict[str, int]) -> str | None
```

## flowroom.pipeline

```text
class Pipeline
    __init__(self, store: Store, *, atomic: bool=True, limit: int=1000)
    start(self, run: str, flow: Flow, *, now: int=0, key: str='start', **facts)
    send(self, run: str, action: str, *, expected: int, now: int, key: str, **args)
    flush(self) -> list[Snapshot | Exception]
bulk(store: Store, flow: Flow, records: Iterable[tuple[str, dict]], *, size: int=250, adaptive: bool=False, atomic: bool=True) -> Iterator[Snapshot | Exception]
parallel_bulk(factory, flow, records, *, workers=4, size=250)
```

## flowroom.planner

```text
class BoundPreview
    __init__(self, app, bind, *, size=64)
    decide(self, domain, policy, facts)
    preview(self, review, *, workflow, policy)
    clear(self)
```

## flowroom.ports

```text
class TypedFlow
    model: type[F]
    flow: Flow
    facts(self, record: F) -> dict
    start(self, record: F, *, now: int=0) -> Snapshot
type Delivery = Callable[[str, int], None]
type Sink = Callable[[str, int, dict], None]
class Ports
    store: Store
    decide(self, run: str, flow: Flow, facts: dict, decision: Callable[[dict], Mapping[str, object]], *, now: int) -> Snapshot
    publish(self, run: str, write: Sink, *, after: int=0, limit: int=100) -> int
    rows(self, desk, actor: str, seat: str) -> Iterator[dict]
    deliver(self, handlers: Mapping[str, Delivery], *, clock: Callable[[], float]) -> bool
```

## flowroom.postgres

```text
class PostgresStore
    __init__(self, dsn: str, *, install=False, compact=False)
    inbox(self, seat, *, limit=100)
    claim(self, now, *, seconds=60, limit=100)
    register(self, flow)
```

## flowroom.review

```text
class Directory
    departments: dict[str, str]
    managers: dict[str, str] = field(default_factory=dict)
    chain(self, member: str) -> tuple[str, ...]
class Review
    seats: tuple[str, ...]
    count: int = 1
    separate: bool = False
    hours: int | None = None
    fallback: str | None = None
    candidates(cls, *roles: str) -> Review
    require(self, count: int) -> Review
    distinct_departments(self) -> Review
    due_in(self, hours: int, *, escalate: str) -> Review
    node(self, then: str, *, start: int=0, calendar: Calendar | None=None) -> dict[str, Any]
    scheduled(self, then: str, *, start: int, calendar: Calendar | None=None, days: int=366) -> dict[str, Any]
    desk(self, store: Store, team: Team, directory: Directory, *, now: int, resolve: Callable[[str, dict[str, Any], Directory], Container[str]] | None=None) -> Desk
    suggest(self, desk: Desk, run: str, path: str, seat: str, actors: Iterable[str], *, load: Mapping[str, float] | None=None) -> str | None
```

## flowroom.rollout

```text
class Progress
    phase: str
    total: int
    applied: int
    problem: str
class Rollout
    store: Store
    plan: Upgrade
    job: str
    reason: str
    canary: int
    prepare(self) -> Rollout
    status(self, *, lock=False) -> Progress
    promote(self)
    resume(self, *, run: str, expected: int, now: int)
    exclude(self, *, run: str, expected: int, reason: str)
    exclusions(self)
    step(self, *, now: int, limit: int=100, accept=None) -> Progress
```

## flowroom.rooms

```text
class Rooms
    decisionroom(self, run, flow, table, facts, *, now: int, project=None)
    ticketroom(self, run, upsert, *, after=0, limit=100)
    ledgerroom(self, run, append, *, after=0, limit=100)
    viewroom(self, desk, actor, seat)
    backroom(self, desk, actor, seat)
    frontroom(self, desk, identity, seat)
    fieldroom(self, desk, actor, commands)
    mailroom(self, enqueue, *, clock)
    engineroom(self, lane, submit, *, now, lease=60)
```

## flowroom.stages

```text
quorum(n: int, *seats: str) -> Stage
first(*seats: str) -> Stage
everyone(*seats: str) -> Stage
```

## flowroom.storage

```text
class Footprint
    events: int
    history_bytes: int
    checkpoints: int
class Compaction
    run: str
    revision: int
    every: int
    retain: int
    before: int
    after: int
    estimated_savings(self) -> int
    execute(self, store)
archive(store, run, file)
restore(store, file)
expand_history(store, run)
```

## flowroom.store

```text
class Store
    __init__(self, path: str | bytes | PathLike[str] | PathLike[bytes]=':memory:') -> None
    close(self) -> None
    register(self, flow: Flow) -> None
    get(self, run: str) -> Snapshot
    start(self, run: str, flow: Flow, *, key: str='start', now: int=0, **facts: Any) -> Snapshot
    send(self, run: str, action: str, *, key: str, expected: int, now: int, **args: Any) -> Snapshot
    inbox(self, seat: str, *, limit: int=100) -> list[tuple[str, str, int | None]]
    case(self, run: str) -> 'Case'
    preview(self, plan: 'Upgrade', *, now: int, after: str='', limit: int=100) -> list[tuple[str, dict[str, Any]]]
    reconcile(self, run: str, *, now: int, delivered: Callable[[str, int], object]) -> list[dict[str, Any]]
    pipeline(self, *, atomic: bool=True, limit: int=1000) -> 'Pipeline'
    bulk(self, flow: Flow, records: Iterable[tuple[str, dict[str, Any]]], **options: Any) -> Iterator[Snapshot | Exception]
    batch(self, run: str, commands: Iterable[Mapping[str, Any]]) -> list[Snapshot]
    page(self, seat: str, *, after: tuple[str, str, int | None] | None=None, limit: int=100) -> list[tuple[str, str, int | None]]
    inspect(self, run: str) -> 'Footprint'
    compaction_plan(self, run: str, *, checkpoint_every: int=100, retain_latest: int=1) -> 'Compaction'
    stream(self, run: str, *, after: int=0, page_size: int=256) -> Iterator[tuple[str, dict[str, Any], Snapshot]]
    history(self, run: str) -> list[tuple[str, dict[str, Any], Snapshot]]
    replay(self, run: str, *, checkpoint: Snapshot | None=None) -> Snapshot
    sweep(self, now: int, *, limit: int=100) -> list[str]
    due(self, now: int, limit: int=100) -> list[str]
    claim(self, now: int, *, seconds: int=60, limit: int=100) -> dict[str, Any] | None
    renew(self, job: Mapping[str, Any], *, now: int, seconds: int=60) -> Snapshot
    metrics(self, now: int) -> dict[str, int]
    prometheus(self, now: int) -> str
    trace(self, run: str) -> list[dict[str, Any]]
    settle(self, job: Mapping[str, Any], *, now: int, success: bool, jitter: int=0) -> Snapshot
```

## flowroom.testing

```text
class Scenario
    flow: Flow
    given(self, **facts) -> Scenario
    expect(self, *paths: str) -> Scenario
    send(self, action: str, **args) -> Scenario
    approve(self, seat: str, *, by: str, path: str | None=None) -> Scenario
    advance(self, *, seconds: int=0, days: int=0) -> Scenario
    deliver(self, path: str, *, fail: bool=False) -> Scenario
    signal(self, path: str, value) -> Scenario
    export(self) -> dict
    assert_completed(self) -> Scenario
class Report
    states: int
    completed: int
    truncated: bool
    missing: frozenset[str]
    deadlocks: tuple
    transitions: frozenset[tuple[str, str]]
    errors: tuple
    assert_no_deadlocks(self) -> None
    assert_all_tasks_reachable(self) -> None
explore(flow: Flow, *, cases=({},), max_states: int=10000, max_steps: int=100, failures: bool=False) -> Report
```

## flowroom.upgrade

```text
class Upgrade
    source: Flow
    target: Flow
    paths: tuple[tuple[str, str], ...] = ()
    keep: tuple[str, ...] = ()
    reset: tuple[str, ...] = ()
    timers: str = 'keep'
    rename(self, old: str, new: str) -> Upgrade
    preserve_votes(self, *seats: str) -> Upgrade
    reset_votes(self, *seats: str) -> Upgrade
    deadlines(self, mode: str) -> Upgrade
    policy(self)
    convert(self, snapshot: Snapshot, now: int) -> Snapshot
    preview(self, snapshot: Snapshot, *, now: int)
    apply(self, store, run: str, *, expected: int, now: int, key: str, reason: str) -> Snapshot
    batch(self, store, rows, *, now: int, reason: str, job: str, dry_run=True)
    suggestions(self)
    rehearse(self, store, *, now: int, limit=500)
    shadow(self, store, run)
    rollout(self, store, *, job: str, reason: str, canary: int=10)
    reverse(self, *, version: int) -> Upgrade
```

## flowroom.verification

```text
class Property
    kind: str
    path: str = ''
always_requires(path: str) -> Property
never_self_approves() -> Property
eventually_completes() -> Property
compensation_is_complete() -> Property
deadlines_are_reachable() -> Property
class Verdict
    rule: Property
    status: str
    reason: str
    scenario: dict | None = None
    pytest(self, module='my_workflow', name='workflow') -> str
class Verification
    results: tuple[Verdict, ...]
    states: int
    truncated: bool
    assert_valid(self, *, allow_bounded=False)
    diff(self, other)
```

## flowroom.worker

```text
work_once(store: Store, handlers, *, clock=time, lease=60)
serve(store, handlers, *, stop, idle=1, clock=time, lease=60, on_error)
```
