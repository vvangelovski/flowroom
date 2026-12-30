# Inspect a workflow in the terminal

Run `python -m flowroom init maintenance > model.json` to create a local definition. The examples below capture the same command functions for testing.

## Create a model file

Keep definitions separate from scenarios that also carry facts and steps.

```python
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from io import StringIO
from contextlib import redirect_stdout
from flowroom.cli import main

root = TemporaryDirectory()
path = Path(root.name) / "model.json"


def capture(*args):
    with redirect_stdout(StringIO()) as stream:
        code = main(list(args))
    return code, stream.getvalue()


code, source = capture("init", "maintenance")
assert code == 0
path.write_text(source)
```

## Build a Markdown reference

The describe command lists nodes, role names and outgoing transitions.

```python
code, markdown = capture("describe", str(path))
assert code == 0 and "safety" in markdown and "reserve" in markdown
```

## Check the topology

Use check for definition validation.

```python
assert capture("check", str(path))[0] == 0
```

## Inspect strict verification

Verify returns zero for all proven, one for unmet checks and two for invalid input. The sample contains human waits without deadlines.

```python
code, report = capture("verify", str(path))
assert code == 1
assert any(v["status"] == "violated" for v in json.loads(report)["results"])
```

## Prepare a scenario

Use a required path to look for a bypass.

```python
scenario = {
    "flow": json.loads(source),
    "facts": {"high": True},
    "steps": [],
    "required": ["routine"],
}
path.write_text(json.dumps(scenario))
assert json.loads(capture("simulate", str(path))[1])[0]["status"] == "running"
```

## Try the shell

Run `python -m flowroom shell scenario.json` interactively. Enter one JSON command per line. Use undo to replay the shorter trace and quit to leave.

```python
from unittest.mock import patch

command = dict(action="vote", path="panel", seat="safety", actor="Ada", now=1)
with patch("sys.stdin", StringIO(json.dumps(command) + "\nundo\nquit\n")):
    code, text = capture("shell", str(path))
assert [json.loads(row)["revision"] for row in text.splitlines()] == [1, 2, 1]
```

## Check the saved scenario

The shell edits an in-memory copy only.

```python
assert json.loads(path.read_text())["steps"] == []
root.cleanup()
```

In Studio, open Inspect and reuse. Enter routine under Required tasks, click Verify and inspect the status for the active inputs. Replay a witness or export the generated tests. Change the module binding to your graph before running pytest. Avoid loading untrusted models in an operator process.
