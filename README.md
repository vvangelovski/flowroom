# Flowroom

<img src="icon.svg" alt="Flowroom" width="88" align="right">

**Durable approval workflows in Python.** Define who needs to act, what happens when a deadline passes, and how an open case moves to a new policy. Run the same workflow in memory, persist it in SQLite or PostgreSQL, or commit it alongside your Django models.

**Python 3.12+** · **Alpha** · **No core dependencies** · [MIT](LICENSE)

[Quick start](#quick-start) · [Django](docs/54-django.md) · [PostgreSQL](docs/08-postgres.md) · [API reference](docs/07-reference.md) · [All guides](docs/index.md)

## Quick start

From a clone of this repository, in a fresh virtual environment, install the core package.

```sh
python -m pip install .
```

For Django or PostgreSQL, use `python -m pip install '.[django]'` or `python -m pip install '.[postgres]'`. Both extras can be installed together with `'.[django,postgres]'`.

### Require two approvals for urgent repairs

A routine inspection takes one reviewer. An urgent repair takes two of three. The first vote leaves the case open.

```python
from flowroom import Flow, choose, end, first, quorum, task

repairs = Flow(
    "repairs",
    1,
    "route",
    route=choose("urgent", "panel", "routine"),
    routine=task(first("quality", "safety"), "done"),
    panel=task(quorum(2, "quality", "safety", "audit"), "done"),
    done=end(),
)

case = repairs.start(urgent=True)
assert case.pending == ("panel",)
case = repairs.apply(case, "vote", now=1, path="panel", seat="quality", actor="Ada")
assert case.status == "running"
case = repairs.apply(case, "vote", now=2, path="panel", seat="audit", actor="Leo")
assert case.status == "completed"
```

The application decides who may act as Ada or Leo. Flowroom checks whether their seats are open and prevents one identity from voting twice on the same task.

## Try it in the browser

Run `python -m flowroom studio` and open [localhost](http://127.0.0.1:8820/). In **Maintenance**, vote as Safety and Quality, then sign as Manager. Claim the reservation, acknowledge it and confirm. The trace ends at revision seven. Studio simulates each action locally. Keep it on loopback and use synthetic data.

## Take a workflow into an application

| When you need to… | Start here |
| --- | --- |
| Resume a purchase after a restart | [Persist a procurement case](docs/02-procurement.md) |
| Handle a timeout or a failed worker | [Timers and compensation](docs/03-operations.md) |
| Commit a Django change and its approval together | [Transactional actions](docs/55-actions.md) |
| Check whether a route can bypass approval | [Bounded verification](docs/35-verification.md) |
| Test a proposed policy against past orders | [Historical replay](docs/52-replay.md) |
| Upgrade open cases gradually | [Canary rollout](docs/39-canary.md) |

## Deployment boundaries

Flowroom is an alpha. Your application authenticates actors, isolates tenants and schedules workers. External services must handle retries safely. Rehearse recovery with representative data before relying on a workflow. See [security guidance](SECURITY.md) and the [release checklist](docs/60-release.md).

## Development

Run `python -S verify.py` for the standalone tests and executable examples. For Django, migration checks and Ruff, install `requirements-dev.txt` and run `python verify.py --full`. See [contributing](CONTRIBUTING.md) and the [offline handbook](flowroom-handbook.html).

## License

[MIT](LICENSE) © 2026 Vasil Vangelovski
