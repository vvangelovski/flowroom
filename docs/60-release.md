# Qualify a local alpha

The core targets Python 3.12+. Django and psycopg are optional. The wheel includes the offline guide under the environment’s share/doc/flowroom directory. Treat this alpha as evaluation software. Keep a verified backup and use synthetic data first.

## Before installing

Build from a trusted checkout with `python -m build` and run the following commands from the resulting dist directory.

```sh
python3.12 -m venv trial
. trial/bin/activate
python -m pip install --no-index --no-deps ./flowroom-0.1.0a1-py3-none-any.whl
flowroom init maintenance > repair.json
flowroom check repair.json
flowroom init procurement > order.json
flowroom verify order.json
```

Run this outside the source checkout. A nonzero verification result requires reading the reported property and bounds. An incomplete search leaves the answer open. See [witnesses](37-witnesses.md).

For the bundled procurement fixture the verifier exits 1. Compensation is proven, the deadline rule is violated and progress is inconclusive. Use `flowroom check order.json` for a topology check.

## Compatibility contract

Treat exported names in [the reference](07-reference.md) as the review surface. Pin the exact alpha while evaluating. Internal modules, experimental tooling and serialized formats may change between alphas. Preserve the old interpreter, package and definitions until you have checked restored histories. Never edit a published definition in place. Increment its version and review proposed stage mappings.

## Release rehearsal

- Run [the qualification commands](34-qualification.md) in the extracted lab. Check the Python matrix, optional extras, wheel installation, static types and browser separately.
- Inspect the benchmark report and the exact source revision tested. Keep slow results and unresolved checks visible.
- Exercise [deployment](25-deployment.md), [worker fencing](43-fencing.md) and restoration against disposable databases. A checkpoint with no final reconciliation is incomplete.
- Keep Studio on loopback with trusted data. The host owns authentication, tenant filtering and external idempotency. Never put secrets in serialized workflow facts.
- Before distribution, confirm package ownership, release authority and a private vulnerability reporting channel.
