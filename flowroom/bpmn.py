"""Conservative single-process BPMN 2.0 interchange. Never evaluates expressions."""

import re
from xml.etree import ElementTree as ET

from .graph import Flow, choose, delay, effect, end, named, require, task, wait
from .stages import quorum

B = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
F = "{urn:flowroom:1}"
KINDS = {
    "task": "userTask",
    "wait": "receiveTask",
    "delay": "intermediateCatchEvent",
    "effect": "serviceTask",
    "choose": "exclusiveGateway",
    "end": "endEvent",
}


def _timer(node, seconds):
    parent = ET.SubElement(node, B + "timerEventDefinition")
    ET.SubElement(parent, B + "timeDuration").text = f"PT{seconds}S"


def export_bpmn(flow: Flow) -> str:
    d = flow.document
    root = ET.Element(B + "definitions", targetNamespace="urn:flowroom:workflow")
    process = ET.SubElement(
        root,
        B + "process",
        {
            "id": "process_" + flow.name,
            "name": flow.name,
            "isExecutable": "false",
            F + "version": str(flow.version),
        },
    )
    ET.SubElement(process, B + "startEvent", id="_start")
    items = d["nodes"]

    def link(a, b, condition=None):
        uid = "_edge" + str(len(process))
        seq = ET.SubElement(
            process, B + "sequenceFlow", id=uid, sourceRef=a, targetRef="node_" + b
        )
        if condition:
            ET.SubElement(seq, B + "conditionExpression").text = condition
        return uid

    link("_start", d["start"])
    for key, n in items.items():
        require("working" not in n, "Working windows require native JSON")
        kind = n["kind"]
        if kind in ("parallel", "join"):
            from .notation import emit

            link(emit(process, key, n), n["then"])
            continue
        if kind == "events":
            uid = "node_" + key
            gateway = ET.SubElement(process, B + "eventBasedGateway", id=uid)
            gateway.set(F + "key", key)
            for i, (event, dest) in enumerate(n["routes"].items()):
                catch = f"_catch_{i}_{key}"
                receiver = ET.SubElement(process, B + "receiveTask", id="node_" + catch)
                receiver.set(F + "event", event)
                link(uid, catch)
                link("node_" + catch, dest)
            if n["timeout"]:
                catch = "_expiry_" + key
                _timer(
                    ET.SubElement(process, B + "intermediateCatchEvent", id="node_" + catch),
                    n["timeout"],
                )
                link(uid, catch)
                link("node_" + catch, n["expired"])
            continue
        require(kind in KINDS, f"Unsupported BPMN node {key} ({kind})")
        uid = "node_" + key
        node = ET.SubElement(process, B + KINDS[kind], id=uid, name=key)
        node.set(F + "key", key)
        if kind == "end":
            continue
        if kind == "choose":
            link(uid, n["yes"], n["field"])
            node.set("default", link(uid, n["no"]))
            continue
        if kind == "task":
            node.set(F + "seats", " ".join(n["seats"]))
            node.set(F + "need", str(n["need"]))
        if kind == "wait":
            node.set(F + "event", n["event"])
        if kind == "effect":
            for route in ("error", "escalation"):
                if route in n:
                    bid = "_" + route + "_" + key
                    boundary = ET.SubElement(
                        process, B + "boundaryEvent", id=bid, attachedToRef=uid
                    )
                    ET.SubElement(boundary, B + route + "EventDefinition")
                    link(bid, n[route])
            node.set(F + "handler", n["name"])
            node.set(F + "attempts", str(n["attempts"]))
            if n["undo"]:
                node.set(F + "undo", n["undo"])
        if kind == "delay":
            _timer(node, n["seconds"])
        link(uid, n["then"])
        if n.get("timeout"):
            timer = ET.SubElement(
                process,
                B + "boundaryEvent",
                id="_timer_" + key,
                attachedToRef=uid,
                cancelActivity="false" if n.get("remind") else "true",
            )
            _timer(timer, n["timeout"])
            link(timer.get("id"), n["expired"])
    ET.indent(root)
    xml = ET.tostring(root, encoding="unicode")
    require(len(xml.encode()) <= 524288, "Export exceeds 512 KiB")
    return xml


def _duration(el):
    require(
        len(el) == 1
        and el[0].tag == B + "timerEventDefinition"
        and len(el[0]) == 1
        and el[0][0].tag == B + "timeDuration"
        and not len(el[0][0])
        and not el[0].attrib
        and not el[0][0].attrib,
        "Expected a single timer duration",
    )
    match = re.fullmatch("PT([1-9][0-9]*)S", (el[0][0].text or "").strip())
    if not match:
        raise ValueError("Use PT<n>S")
    return int(match[1])


def load_bpmn(xml: str, *, version=None) -> Flow:
    require(
        type(xml) is str and len(xml.encode()) <= 524288 and "<!" not in xml,
        "Expected plain XML under 512 KiB",
    )
    try:
        root = ET.fromstring(xml)
    except ET.ParseError as e:
        raise ValueError("Malformed BPMN") from e
    require(root.tag == B + "definitions", "Expected definitions")
    ids = [x.attrib["id"] for x in root.iter() if "id" in x.attrib]
    require(len(set(ids)) == len(ids), "Duplicate ID")
    messages = {
        e.attrib["id"]: e
        for e in root.findall(B + "message")
        if "id" in e.attrib and not len(e) and set(e.attrib) <= {"id", "name"}
    }
    for item in messages.values():
        root.remove(item)
    for item in root.iter(B + "messageEventDefinition"):
        name = item.get("messageRef", "")
        require(name in messages, "Missing message")
        item.set("messageRef", messages[name].get("name", name))
    for item in root.iter():
        require(
            (
                item.tag
                in {
                    B + "timeDuration",
                    B + "conditionExpression",
                    B + "loopCardinality",
                    B + "completionCondition",
                }
                or not (item.text or "").strip()
            )
            and not (item.tail or "").strip(),
            "Unexpected BPMN text",
        )
    try:
        return _parse(root, version, 0)
    except (KeyError, TypeError, IndexError) as e:
        raise ValueError(f"Invalid BPMN reference or field {e}") from e


def _parse(root, version, depth, pool=None):
    from .notation import normalize, region

    regions = normalize(root, depth, pool)
    process = root[0]
    require(
        set(root.attrib) <= {"targetNamespace", "id", "exporter", "exporterVersion"}
        and set(process.attrib) <= {"id", "name", "isExecutable", F + "version"},
        "Unsupported model attributes",
    )
    fields = {
        "userTask": {F + "seats", F + "need"},
        "exclusiveGateway": {"default"},
        "serviceTask": {F + "handler", F + "undo", F + "attempts"},
        "receiveTask": {F + "event"},
        "boundaryEvent": {"attachedToRef", "cancelActivity"},
        "sequenceFlow": {"sourceRef", "targetRef"},
        "startEvent": set(),
        "endEvent": set(),
        "intermediateCatchEvent": set(),
    }
    ids = set()
    elements = {}
    edges: dict[str, list[tuple[str, str, str | None]]] = {}
    keys: dict[str, str] = {}
    handlers: dict = {}
    reminders = set()
    start = []
    timers = {}
    for el in process:
        kind = el.tag.removeprefix(B)
        require(el.tag.startswith(B) and kind in fields, f"Unsupported BPMN element {kind}")
        uid = el.get("id")
        if not uid or uid in ids:
            raise ValueError("Duplicate or missing ID")
        ids.add(uid)
        require(
            set(el.attrib) <= fields[kind] | {"id", "name", F + "key"},
            "Unsupported BPMN attribute",
        )
        if kind == "sequenceFlow":
            cond = None
            if len(el):
                require(
                    len(el) == 1
                    and el[0].tag == B + "conditionExpression"
                    and not len(el[0])
                    and not el[0].attrib,
                    "Unsupported expression",
                )
                cond = (el[0].text or "").strip()
                require(named(cond), "Use a boolean field name")
            edges.setdefault(el.get("sourceRef", ""), []).append(
                (uid, el.get("targetRef", ""), cond)
            )
            continue
        elements[uid] = el
        if kind not in ("boundaryEvent", "intermediateCatchEvent"):
            require(not len(el), "Unsupported nested BPMN content")
        if kind == "startEvent":
            start.append(uid)
        elif kind == "boundaryEvent":
            host = el.get("attachedToRef")
            flag = el.get("cancelActivity", "true")
            if len(el) == 1 and el[0].tag in (
                B + "errorEventDefinition",
                B + "escalationEventDefinition",
            ):
                route = el[0].tag.removeprefix(B).removesuffix("EventDefinition")
                require(
                    flag == "true"
                    and not len(el[0])
                    and not el[0].attrib
                    and route not in handlers.setdefault(host, {}),
                    "Unsupported boundary",
                )
                handlers[host][route] = uid
                continue
            if flag == "false":
                reminders.add(host)
            require(
                host not in timers and flag in ("true", "false"),
                "Expected one interrupting timer",
            )
            timers[host] = (uid, _duration(el))
        else:
            key = el.get(F + "key", uid)
            require(named(key) and key not in keys.values(), "Node identifiers must be unique")
            keys[uid] = key
    require(
        len(start) == 1 and edges.keys() <= elements.keys() and timers.keys() <= keys.keys(),
        "Invalid start or reference",
    )

    def one(uid):
        links = edges.get(uid, [])
        require(
            len(links) == 1 and links[0][2] is None and links[0][1] in keys,
            "Expected one unconditional successor",
        )
        return keys[links[0][1]]

    require(
        all(h in keys and elements[h].tag == B + "serviceTask" for h in handlers)
        and all(h in keys and elements[h].tag == B + "userTask" for h in reminders),
        "Invalid boundary host",
    )
    nodes = {}
    for uid, key in keys.items():
        el = elements[uid]
        kind = el.tag.removeprefix(B)
        require(
            uid not in timers or kind in ("userTask", "receiveTask"),
            "Unexpected boundary timer",
        )
        if kind == "endEvent":
            require(uid not in edges, "End has outgoing links")
            nodes[key] = end()
        elif kind == "exclusiveGateway":
            links = edges.get(uid, [])
            yes = [e for e in links if e[2] and e[0] != el.get("default")]
            no = [e for e in links if e[0] == el.get("default") and not e[2]]
            require(
                len(links) == 2 and yes and no and all(e[1] in keys for e in links),
                "Expected boolean and default edges",
            )
            nodes[key] = choose(yes[0][2] or "", keys[yes[0][1]], keys[no[0][1]])
        else:
            dest = one(uid)
            opts = {}
            if uid in timers:
                timer, seconds = timers[uid]
                opts = {"timeout": seconds, "expired": one(timer)}
            if uid in regions:
                require(not opts, "Unsupported subprocess timer")
                if regions[uid][0] == "events":
                    from .graph import events

                    _, routes, expiry = regions[uid]
                    nodes[key] = events(
                        timeout=expiry[0],
                        expired=keys[expiry[1]] if expiry[0] else None,
                        **{name: keys[target] for name, target in routes.items()},
                    )
                else:
                    nodes[key] = region(regions[uid], dest)
            elif kind == "userTask":
                seats = el.get(F + "seats", key).split()
                nodes[key] = task(quorum(int(el.get(F + "need", "1")), *seats), dest, **opts)
                if uid in reminders:
                    nodes[key]["remind"] = True
            elif kind == "receiveTask":
                nodes[key] = wait(el.get(F + "event", key), dest, **opts)
            elif kind == "serviceTask":
                nodes[key] = effect(
                    el.get(F + "handler", key),
                    dest,
                    attempts=int(el.get(F + "attempts", "3")),
                    undo=el.get(F + "undo"),
                )
                nodes[key].update({route: one(b) for route, b in handlers.get(uid, {}).items()})
            else:
                nodes[key] = delay(_duration(el), dest)
    return Flow.load(
        {
            "name": process.get("name", process.get("id")),
            "version": int(process.get(F + "version", "1")) if version is None else version,
            "start": one(start[0]),
            "nodes": nodes,
        }
    )
