# Graph patterns

A Flow has a stable name, a positive version and a local start node. Use keyword arguments to give each step a name. The order of declarations is irrelevant. A step names its successor explicitly.

## Run two checks at once

A repair may proceed only when the work area is clear and the part has arrived. The first branch needs an authorized person's vote. The second waits for a message.

```python
from flowroom import Flow, call, end, everyone, parallel, task, wait

inspection = Flow("inspection", 1, "check", check=task(everyone("technician"), "ok"), ok=end())
stock = Flow("stock", 1, "receive", receive=wait("part_arrived", "ok"), ok=end())
job = Flow(
    "repair",
    1,
    "prepare",
    prepare=parallel(site=inspection, parts=stock, then="sign"),
    sign=task(everyone("manager"), "done"),
    done=end(),
)
s = job.start()
assert set(s.pending) == {"prepare/site/check", "prepare/parts/receive"}
```

Each child has its own node namespace. A slash separates the parent node, branch name and child node. Each child sees the same facts. Give independent callback fields distinct names. A parallel node releases its successor after every branch ends.

```python
path = "prepare/parts/receive"
token = s.data["active"][path]["token"]
s = job.apply(s, "signal", path=path, token=token, event="part_arrived", now=2)
assert s.pending == ("prepare/site/check",)
s = job.apply(s, "vote", path=s.pending[0], seat="technician", actor="Kim", now=3)
assert s.pending == ("sign",)
assert (
    job.apply(s, "vote", path="sign", seat="manager", actor="Ben", now=4).status == "completed"
)
```

## Reuse one subprocess

```python
repeat = Flow("audit", 1, "inspect", inspect=call(inspection, "done"), done=end())
assert repeat.start().pending == ("inspect/child/check",)
assert Flow.load(repeat.document).document == repeat.document
```

The parent embeds a copy of the child's definition. A later version of the child cannot silently change an existing case. Rebuild and version the parent for future work.

## Ask again and reject a stale answer

```python
from flowroom import Conflict, choose

request = Flow(
    "request",
    1,
    "ask",
    ask=wait("complete", "route"),
    route=choose("complete", "done", "ask"),
    done=end(),
)
s = request.start()
old = s.data["active"]["ask"]["token"]
s = request.apply(s, "signal", path="ask", event="complete", token=old, value=False, now=5)
new = s.data["active"]["ask"]["token"]
assert new != old
try:
    request.apply(s, "signal", path="ask", event="complete", token=old, value=True, now=6)
except Conflict:
    assert s.pending == ("ask",)
else:
    raise AssertionError("An old callback advanced the new activation")
assert (
    request.apply(
        s, "signal", path="ask", event="complete", token=new, value=True, now=6
    ).status
    == "completed"
)
```

Event name, active path and token identify the current wait within a case. The external sender must also identify the correct case. Put authentication and payload validation at the ingress boundary.

## Check the failure path

```python
try:
    Flow("broken", 1, "route", route=choose("ready", "done", "route"), done=end())
except Conflict as error:
    assert "cycle" in str(error)
else:
    raise AssertionError("A branch can spin forever")
```

Every node must be reachable and have a structural path to an end. Automatic cycles are rejected. A wait, timer, task or effect can suspend a loop. Use a business limit on retries when an outside actor can keep a case open indefinitely.
