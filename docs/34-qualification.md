# Reproduce the evidence
The standalone repository includes the engine checks. Integrated comparisons, historical baselines and raw benchmark results require a separate lab workspace.


Use the standalone source for the engine and the comparison folder for the integrated desk. Run scripts from the directory that contains them. They write local evidence files. Work on a fresh copy to keep the original measurements. Use an unprivileged Linux account and a disposable workspace. The database launcher accepts no remote target.

## Choose a check

| Question | Local command | Dependencies |
|---|---|---|
| Does the engine work by itself? | `python -S verify.py` | Python 3.12+ |
| Are public signatures current? | `python -S reference.py --check` | Python 3.12 |
| Are Django, migrations, docs and style clean? | `python verify.py --full` | requirements-dev.txt |
| Do the chosen defects break tests? | `python -S mutations.py` | Standard library |
| Does the installed workflow match the shared BPMN tasks? | `python shared_corpus.py` | requirements-lab.txt |
| Do generated traces preserve receipts? | `python -m pytest -q property_checks.py` | requirements-lab.txt |
| Can I reproduce the frozen performance calculations? | `python -S evidence.py` | Extracted source with results |
| Can I rebuild the offline guide? | `python make_guide.py` | Markdown |
| Is the optional Room integration working? | `PYTHONPATH=../comparison python rooms_check.py` | Lab bundle and requirements-rooms.txt |

Use `python -m mypy --ignore-missing-imports --check-untyped-defs flowroom` for typing. Run `ruff format --check .` and `ruff check .` independently when developing. Browser checks need Playwright with Chromium installed. Start `python -m flowroom studio` and run `python browser_test.py` in another terminal. Set CHROMIUM to an existing local executable when needed.

## PostgreSQL and failure drills

Install requirements-postgres.txt first. Each command starts a fresh temporary cluster on loopback. The replica drill also starts a standby. Keep assertions enabled. Use a trusted copy of the old Python sources since the comparison executes them.

```sh
python pg_lab.py
python cluster.py race
python cluster.py faults
python cluster.py replication
python cluster.py compat_lab ../baselines/M30 ../baselines/M55
python cluster.py paired ../baselines/M30 ../baselines/M55
python cluster.py resilience
python endure.py qualification --attempts 2
# Extended alternative on a fresh copy
python endure.py soak --attempts 2
```

The baselines are included only with the full comparison lab. For quick development smoke tests a shorter soak is possible. The full evidence check requires both runs. Use `python -S evidence.py --partial` to inspect a snapshot while they run. In a fresh copy, move the delivered qualification.json and soak.json aside before launching the controller. Repeated benchmark runs replace their own JSON files. Recheck on the same hardware and storage settings before adopting a local latency budget.

## Capacity and retention

```sh
python -S rollout_lab.py
python -S history_lab.py
python -S scale.py
python -S performance.py
python -S volume.py 2000000
```

The last command writes about ten gigabytes to a temporary SQLite file and needs additional space for its journal and safety margin. Allow at least fourteen gigabytes free. The history fixture uses synthetic repeated facts. Measure compaction with your payload sizes. Logical text savings cannot predict the database file size.

## Interpret the comparison

The integrated survey uses three implementations sharing an application shell. The standalone paired test uses two durable commands on one simple human workflow. The BPMN corpus compares the ordered sets of ready tasks. These timings answer different questions. Keep them separate. To assess a production application, replay its case distribution on its deployment hardware and include authentication, integrations and external service latency.

## Read the M60 measurements

The paired script creates four isolated databases on one local PostgreSQL cluster. It uses M30, M55, M60 and M60 compact on equivalent two-command cases. It discards one warm-up and rotates twelve orders, balancing each implementation across all four positions. Each round has 100 cases per domain. WAL figures come from log sequence number differences. Keep the cluster dedicated to the experiment. Report the median of round means even when a target is missed.

The shared BPMN corpus preserves the original 100 models and expands to 504 across both domains. Width ranges from one to fourteen and depth from one to nine. When constant width would yield a product of fan-outs greater than 3,125, the first and last stages use that width and the middle stages use one seat. Both engines receive identical XML. The runner compares the exact ordered sets of ready tasks with an independent expected trace and checks the Flowroom export round trip. Execution measurements exclude parsing, model construction and database persistence. The optional final signoff adds another human wait.

Use `python -S rollout_lab.py` to exercise two 500,000-case upgrades with a forced rollback and database reopens. These are local SQLite runs. PostgreSQL also runs a smaller concurrent upgrade and tests fleet admission across eight connections. The four-hour soak targets four complete cases per second. Inspect throughput under your own burst profile separately.

## Recheck coverage locally

Use a separate virtual environment with requirements-dev.txt, requirements-postgres.txt and requirements-lab.txt. Install the optional Room dependencies from requirements-rooms.txt for the integration step. Run these commands from the standalone folder of the full lab.

```sh
python -m coverage run --branch --source=flowroom -m unittest discover
python -m coverage run --branch --append --source=flowroom django_demo.py
python -m coverage run --branch --append --source=flowroom django_checks.py
python -m coverage run --branch --append --source=flowroom -m flowroom init maintenance > sample.json
PYTHONPATH=../comparison python -m coverage run --branch --append --source=flowroom rooms_check.py
python -m coverage run --branch --append --source=flowroom -m pytest -q property_checks.py
python pg_lab.py --coverage
python -m coverage report --precision=2 --fail-under=99.7 -m
```

The combined percentage counts statements and branches. Only the selected 300 source changes are covered by the mutation score. Inspect mutations.json for the changed expression and an example failing test. A surviving change or a timeout fails that check.

Read endurance.json for checkpointed progress. Only a reconciled segment counts toward continuous qualification. A new invocation starts a fresh cluster and never stitches partial runs together.

## Interpret the adaptive comparison

The comparison lab runs seven implementations in a rotating order on each of two 10,000-row datasets. Bound and adaptive use a host-supplied immutable policy evaluator. Bound skips sample caching entirely. Adaptive tries to reuse repeated decisions first. Compare against the bound Django and bound Viewflow variants when all hosts can use the prebuilt policy. A fixed policy may be quicker with BoundPreview alone.
