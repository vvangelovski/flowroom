# Local development

Use a disposable checkout with Python 3.12 or later. Start with python -S verify.py. For the optional matrix install requirements-dev.txt and the extras listed in docs/34-qualification.md. Run ruff format, ruff check . and python verify.py --full before sharing a change.

Keep framework imports behind optional modules. Test public behavior using small deterministic cases, including failures and retries. Check both maintenance and procurement for changes to routing or persistence. Add a runnable chapter example, regenerate signatures with python -S reference.py and build the offline handbook with python make_guide.py. Update the expected example counts in verify.py only after checking the actual chapter breakdown.

Avoid credentials, personal data and production databases. All performance claims should identify the fixture, engine, sample unit, query count and failure cases tested.
