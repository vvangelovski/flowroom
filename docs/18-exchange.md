# Exchange BPMN and inspect changes

Start the local studio. Pin the current version, change a threshold and compare. The simulator applies the original facts and commands to the edited definition. Upgrade preview requires a higher version. A replay failure is useful evidence of a breaking change.

## Convert an existing definition

The Python methods use XML strings. Use pathlib for files.

```python
from flowroom import Flow, task, first, end, parallel, join
from flowroom.notation import compatibility, layout, diagram

unit = Flow("inspection", 1, "check", check=task(first("lead"), "ok"), ok=end())
xml = unit.to_bpmn()
assert Flow.from_bpmn(xml).document == unit.document
```

## Check a file before accepting it

The report contains a reason for rejected input. Import still requires domain review.

```python
assert unit.compatibility()["accepted"]
assert compatibility(xml)["accepted"]
bad = xml.replace("userTask", "scriptTask")
assert not compatibility(bad)["accepted"]
```

## Preserve parallel regions

An explicit split and matching merge contain a subprocess per named branch.

```python
checks = Flow("work", 1, "all", all=parallel(then="ok", safety=unit, quality=unit), ok=end())
assert Flow.from_bpmn(checks.to_bpmn()).document == checks.document
```

## Select an inclusive subset

The list selector is a Flowroom extension. Another tool may discard it.

```python
selected = Flow(
    "work",
    1,
    "some",
    some=join(then="ok", enabled_by="teams", safety=unit, quality=unit),
    ok=end(),
)
roundtrip = Flow.from_bpmn(selected.to_bpmn())
assert roundtrip.start(teams=["safety"]).pending == ("some/safety/check",)
```

## Reject lossy conversion

Early quorums require native JSON so that sibling cancellation stays explicit.

```python
race = Flow("work", 1, "race", race=join(then="ok", need=1, a=unit, b=unit), ok=end())
try:
    race.to_bpmn()
except ValueError:
    assert race.document["nodes"]["race"]["need"] == 1
```

## Carry diagram bounds

Use top-level native names when exporting. Layout reads BPMN element IDs. These helpers preserve shape bounds only.

```python
placed = diagram(unit, {"check": (10, 20, 160, 80)})
assert layout(placed)["node_check"] == (10, 20, 160, 80)
```

## Compare the same facts

Pin a scenario before editing the model.

```python
from flowroom.cli import comparison

before = {"flow": unit.document, "facts": {}, "steps": []}
next_version = unit.document | {"version": 2}
assert "migration" in comparison(before, next_version)
```

## Inspect a threshold change

The definition comparison is structural. Simulate more than one route before upgrading.

```python
from flowroom import everyone

next_version["nodes"]["check"] = task(everyone("lead", "safety"), "ok")
report = comparison(before, next_version)
assert report["changed"] == ["check"]
assert report["pending"] == [["check"], ["check"]]
```

## Studio shortcuts

Drag a node or focus it and press Alt plus an arrow key. Auto layout resets positions. Export SVG preserves the current map. Use nested details to inspect child nodes. Replay and Step highlight historical work. Enter an exact path to pause on a breakpoint. Clicking a command in the timeline rewinds the draft, so export a copy first. Layout offsets are session-local.

## Interchange contract

The importer accepts structured parallel regions, selected inclusive branches, repeated calls to embedded acyclic processes, fixed user task instances, isolated event races and a limited boundary profile. Put the main process first. Semantic round trips can change XML structure. Use the geometry helpers to retain bounds and edge waypoints separately. There is no generic expression evaluator, arbitrary inclusive merge or full BPMN conformance claim. See [message races](26-events.md) and [boundary events](27-boundaries.md) for working examples.
