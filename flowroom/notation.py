"""Structured BPMN profile. Normalize only proven single-entry/single-exit regions."""

from copy import deepcopy
from xml.etree import ElementTree as ET

from .graph import Flow, end, join, named, parallel, require, task
from .stages import quorum

B = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
F = "{urn:flowroom:1}"
DI = "{http://www.omg.org/spec/BPMN/20100524/DI}"
DC = "{http://www.omg.org/spec/DD/20100524/DC}"


def layout(xml: str) -> dict:
    import math

    from .bpmn import load_bpmn

    load_bpmn(xml)
    result = {}
    for shape in ET.fromstring(xml).iter(DI + "BPMNShape"):
        bounds = shape.find(DC + "Bounds")
        if bounds is not None:
            dims = tuple(float(bounds.attrib[k]) for k in ("x", "y", "width", "height"))
            require(all(map(math.isfinite, dims)) and min(dims[2:]) > 0, "Invalid bounds")
            result[shape.attrib["bpmnElement"]] = dims
    return result


def diagram(flow: Flow, positions: dict, routes=None) -> str:
    from .bpmn import export_bpmn

    root = ET.fromstring(export_bpmn(flow))
    sheet = ET.SubElement(root, DI + "BPMNDiagram", id="sheet")
    plane = ET.SubElement(sheet, DI + "BPMNPlane", id="plane", bpmnElement=root[0].attrib["id"])
    for key, (x, y, w, h) in positions.items():
        require(key in flow.document["nodes"], "Unknown shape")
        shape = ET.SubElement(
            plane, DI + "BPMNShape", id="shape_" + key, bpmnElement="node_" + key
        )
        ET.SubElement(shape, DC + "Bounds", x=str(x), y=str(y), width=str(w), height=str(h))
    for key, points in (routes or {}).items():
        line = ET.SubElement(plane, DI + "BPMNEdge", id="line_" + key, bpmnElement=key)
        for x, y in points:
            ET.SubElement(line, WAYPOINT, x=str(x), y=str(y))
    xml = ET.tostring(root, encoding="unicode")
    waypoints(xml)
    layout(xml)
    return xml


def emit(process, key, n):
    from .bpmn import export_bpmn

    if n.get("need") is not None:
        from .graph import instances

        branches = n["branches"]
        review = branches.get("item0", {}).get("nodes", {}).get("review", {})
        require(
            review.get("kind") == "task"
            and instances(
                quorum(review["need"], *review["seats"]),
                len(branches),
                n["then"],
                complete=n["need"],
            )
            == n,
            "Only uniform approval instances support threshold export",
        )
        uid = "node_" + key
        el = ET.SubElement(process, B + "userTask", id=uid, name=key)
        el.set(F + "key", key)
        el.set(F + "seats", " ".join(review["seats"]))
        el.set(F + "need", str(review["need"]))
        mi = ET.SubElement(el, B + "multiInstanceLoopCharacteristics", isSequential="false")
        ET.SubElement(mi, B + "loopCardinality").text = str(len(branches))
        ET.SubElement(
            mi, B + "completionCondition"
        ).text = f"nrOfCompletedInstances >= {n['need']}"
        return uid
    tag = B + ("inclusiveGateway" if n.get("enabled_by") else "parallelGateway")
    uid = "node_" + key
    merge = "_merge_" + key
    gate = ET.SubElement(process, tag, id=uid, name=key, gatewayDirection="Diverging")
    gate.set(F + "key", key)
    if n["kind"] == "join":
        gate.set(F + "join", "true")
    if n.get("enabled_by"):
        gate.set(F + "selector", n["enabled_by"])
    ET.SubElement(process, tag, id=merge, gatewayDirection="Converging")
    for i, (branch, doc) in enumerate(n["branches"].items()):
        stem = f"_b{len(process)}_{i}_"
        sub = ET.SubElement(process, B + "subProcess", id=stem, name=doc["name"])
        sub.set(F + "branch", branch)
        sub.set(F + "version", str(doc["version"]))
        xml = ET.fromstring(export_bpmn(Flow.load(doc)))[0]
        for el in xml.iter():
            for k in ("id", "sourceRef", "targetRef", "default", "attachedToRef"):
                if k in el.attrib:
                    el.set(k, stem + el.attrib[k])
        sub.extend(xml)
        edge = ET.SubElement(
            process, B + "sequenceFlow", id=stem + "in", sourceRef=uid, targetRef=stem
        )
        if n.get("enabled_by"):
            ET.SubElement(edge, B + "conditionExpression").text = branch
        ET.SubElement(
            process, B + "sequenceFlow", id=stem + "out", sourceRef=stem, targetRef=merge
        )
    return merge


def normalize(root, depth, pool=None):
    from .bpmn import _parse

    require(depth <= 12, "BPMN nesting limit")
    for child in list(root):
        if child.tag == DI + "BPMNDiagram":
            root.remove(child)
    require(len(root) > 0 and all(x.tag == B + "process" for x in root), "Expected processes")
    p = root[0]
    if pool is None:
        pool = {e.attrib["id"]: e for e in root[1:]}
        refs = {e.get("calledElement") for e in root.iter(B + "callActivity")}
        require(set(pool) == refs, "Supply referenced processes after the main process")
        reached = set()
        todo: list = [(p, ())]
        cost = 0
        while todo:
            process, ancestry = todo.pop()
            cost += sum(1 for _ in process.iter())
            require(cost <= 16384 and len(ancestry) <= 12, "Expansion limit")
            for call in process.iter(B + "callActivity"):
                name = call.attrib["calledElement"]
                require(name in pool and name not in ancestry, "Recursive call")
                reached.add(name)
                todo.append((pool[name], (*ancestry, name)))
        require(reached == set(pool), "Unreachable process")
        for item in list(root)[1:]:
            root.remove(item)
    ids = {e.get("id"): e for e in p}
    require(len(ids) == len(p) and None not in ids, "Invalid element IDs")
    repl = {}

    def childflow(el):
        if el.tag == B + "callActivity":
            require(
                not len(el) and set(el.attrib) <= {"id", "name", "calledElement", F + "key"},
                "Unsupported call settings",
            )
            proc = deepcopy(pool[el.attrib["calledElement"]])
        else:
            require(
                el.tag == B + "subProcess"
                and set(el.attrib) <= {"id", "name", F + "branch", F + "key", F + "version"},
                "Unsupported subprocess",
            )
            proc = ET.Element(
                B + "process", id=el.attrib["id"], name=el.get("name", el.attrib["id"])
            )
            proc.set(F + "version", el.get(F + "version", "1"))
            proc.extend(el)
        wrapper = ET.Element(B + "definitions")
        wrapper.append(proc)
        return _parse(wrapper, None, depth + 1, pool)

    def stub(el, branches):
        uid = el.attrib["id"]
        key = el.get(F + "key", uid)
        el.clear()
        el.tag = B + "userTask"
        el.set("id", uid)
        el.set(F + "key", key)
        repl[uid] = branches

    def edges(key, field="sourceRef"):
        return [e for e in p if e.tag == B + "sequenceFlow" and e.get(field) == key]

    def clean(edge):
        require(
            set(edge.attrib) <= {"id", "sourceRef", "targetRef", "name"} and not len(edge),
            "Unexpected branch edge",
        )

    for g in list(p):
        if g not in p or g.tag not in (B + "parallelGateway", B + "inclusiveGateway"):
            continue
        uid = g.attrib["id"]
        outs = edges(uid)
        if len(outs) < 2 and g.get("gatewayDirection") != "Diverging":
            continue
        require(
            g.get("gatewayDirection", "Diverging") == "Diverging"
            and set(g.attrib)
            <= {"name", "id", "gatewayDirection", F + "join", F + "key", F + "selector"},
            "Unsupported split",
        )
        selector = g.get(F + "selector")
        require(
            (g.tag == B + "inclusiveGateway") == bool(selector),
            "Inclusive gateway needs a Flowroom list selector",
        )
        branches = {}
        merge = None
        remove = []
        for e in outs:
            a = ids[e.attrib["targetRef"]]
            aid = a.attrib["id"]
            name = a.get(F + "branch", aid)
            require(
                name not in branches
                and named(name)
                and len(edges(aid, "targetRef")) == 1
                and len(edges(aid)) == 1,
                "Expected isolated branches",
            )
            if selector:
                require(
                    len(e) == 1
                    and e[0].tag == B + "conditionExpression"
                    and not len(e[0])
                    and not e[0].attrib
                    and e[0].text == name,
                    "Unsupported branch expression",
                )
                e.remove(e[0])
            clean(e)
            if a.tag == B + "userTask":
                require(
                    not len(a) and set(a.attrib) <= {"id", "name", F + "need", F + "seats"},
                    "Unsupported branch task",
                )
                seats = a.get(F + "seats", aid).split()
                branches[name] = Flow(
                    name,
                    1,
                    "review",
                    review=task(quorum(int(a.get(F + "need", "1")), *seats), "done"),
                    done=end(),
                )
            else:
                branches[name] = childflow(a)
            out = edges(aid)[0]
            clean(out)
            dest = ids[out.attrib["targetRef"]]
            require(
                dest is not g and dest.tag == g.tag and (merge is None or dest is merge),
                "Branches must rejoin",
            )
            merge = dest
            remove.extend([e, a, out])
        require(
            merge is not None
            and set(merge.attrib) <= {"id", "name", "gatewayDirection"}
            and merge.get("gatewayDirection", "Converging") == "Converging",
            "Expected join",
        )
        assert merge is not None
        mid = merge.attrib["id"]
        require(
            len(edges(mid)) == 1 and len(edges(mid, "targetRef")) == len(outs), "Shared join"
        )
        edges(mid)[0].set("sourceRef", uid)
        for el in [*remove, merge]:
            p.remove(el)
        stub(
            g,
            (
                "join" if selector or g.get(F + "join") == "true" else "parallel",
                selector,
                branches,
            ),
        )
    for e in p:
        if e.tag in (B + "subProcess", B + "callActivity"):
            stub(e, ("parallel", None, {"child": childflow(e)}))
        elif (
            e.tag == B + "intermediateCatchEvent"
            and len(e) == 1
            and e[0].tag == B + "messageEventDefinition"
        ):
            require(not len(e[0]) and set(e[0].attrib) == {"messageRef"}, "Unsupported message")
            e.set(F + "event", e[0].attrib["messageRef"])
            e.remove(e[0])
            e.tag = B + "receiveTask"
        elif (
            e.tag == B + "userTask"
            and len(e) == 1
            and e[0].tag == B + "multiInstanceLoopCharacteristics"
        ):
            loop = e[0]
            require(
                set(e.attrib) <= {"id", "name", F + "seats", F + "need", F + "key"}
                and set(loop.attrib) <= {"isSequential"}
                and loop.get("isSequential", "false") in ("true", "false")
                and len(loop) in (1, 2)
                and loop[0].tag == B + "loopCardinality"
                and not len(loop[0])
                and not loop[0].attrib,
                "Only fixed instances",
            )
            count = int(loop[0].text or "0")
            require(1 <= count <= 32, "Use 1–32 instances")
            roles = e.get(F + "seats", e.attrib["id"]).split()
            threshold = None
            if len(loop) == 2:
                import re

                value = re.fullmatch(
                    r"nrOfCompletedInstances\s*>=\s*([1-9][0-9]*)", (loop[1].text or "").strip()
                )
                require(
                    loop[1].tag == B + "completionCondition"
                    and not len(loop[1])
                    and not loop[1].attrib
                    and value,
                    "Unsupported completion condition",
                )
                assert value
                threshold = int(value[1])
            stub(
                e,
                (
                    "instances",
                    quorum(int(e.get(F + "need", "1")), *roles),
                    (count, threshold, loop.get("isSequential") == "true"),
                ),
            )
    from .bpmn import _duration

    for g in list(p.findall(B + "eventBasedGateway")):
        uid = g.attrib["id"]
        require(
            set(g.attrib) <= {"id", "name", F + "key", "gatewayDirection"}
            and g.get("gatewayDirection", "Diverging") == "Diverging"
            and not len(g),
            "Unsupported race",
        )
        routes = {}
        expiry = (None, None)
        outgoing = edges(uid)
        require(2 <= len(outgoing) <= 33, "Invalid race width")
        for edge in outgoing:
            clean(edge)
            target = edge.attrib["targetRef"]
            el = ids[target]
            require(
                len(edges(target, "targetRef")) == len(edges(target)) == 1
                and set(el.attrib) <= {"id", "name", F + "event"}
                and not any(x.get("attachedToRef") == target for x in p),
                "Shared catch",
            )
            follow = edges(target)[0]
            clean(follow)
            dest = follow.attrib["targetRef"]
            if el.tag == B + "receiveTask" and not len(el):
                event = el.get(F + "event", target)
                require(
                    event not in routes and event not in ("timeout", "expired"),
                    "Duplicate or reserved event",
                )
                routes[event] = dest
            else:
                require(
                    el.tag == B + "intermediateCatchEvent" and expiry[0] is None,
                    "Expected single timer",
                )
                expiry = (_duration(el), dest)
            p.remove(el)
            p.remove(follow)
            if edge is outgoing[0]:
                edge.set("targetRef", dest)
            else:
                p.remove(edge)
        stub(g, ("events", routes, expiry))
    return repl


def region(spec, dest):
    kind, selector, children = spec
    if kind == "instances":
        from .graph import instances

        size, threshold, sequential = children
        return instances(selector, size, dest, complete=threshold, sequential=sequential)
    if kind == "join":
        return join(then=dest, enabled_by=selector, **children)
    return parallel(then=dest, **children)


def compatibility(xml: str) -> dict:
    from .bpmn import load_bpmn

    try:
        flow = load_bpmn(xml)
        return {"accepted": True, "name": flow.name, "nodes": len(flow._nodes)}
    except (ValueError, KeyError, TypeError) as e:
        return {"accepted": False, "reason": str(e)}


WAYPOINT = "{http://www.omg.org/spec/DD/20100524/DI}waypoint"


def waypoints(xml: str) -> dict:
    import math

    from .bpmn import load_bpmn

    load_bpmn(xml)
    root = ET.fromstring(xml)
    valid = {e.get("id") for e in root.iter(B + "sequenceFlow")}
    result = {}
    for line in root.iter(DI + "BPMNEdge"):
        key = line.attrib["bpmnElement"]
        points = tuple(
            (float(e.attrib["x"]), float(e.attrib["y"])) for e in line.findall(WAYPOINT)
        )
        require(
            key in valid
            and key not in result
            and len(points) >= 2
            and all(math.isfinite(v) for pair in points for v in pair),
            "Invalid waypoints",
        )
        result[key] = points
    return result
