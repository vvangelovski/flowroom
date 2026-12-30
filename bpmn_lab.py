"""Shared executable BPMN corpus. Requires SpiffWorkflow in the lab only."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter

from SpiffWorkflow.bpmn.parser.BpmnParser import BpmnParser
from SpiffWorkflow.bpmn.workflow import BpmnWorkflow
from SpiffWorkflow.task import TaskState

from flowroom import Flow


def corpus(domain, parallel):
    a, b, c = (
        ("safety", "quality", "manager")
        if domain == "maintenance"
        else ("finance", "director", "buyer")
    )
    edges = [("start", a), (a, b), (b, c), (c, "done")]
    elements = ""
    if parallel:
        elements = '<parallelGateway id="split"/><parallelGateway id="merge"/>'
        edges = [
            ("start", "split"),
            ("split", a),
            ("split", b),
            (a, "merge"),
            (b, "merge"),
            ("merge", c),
            (c, "done"),
        ]
    elements += "".join(f'<userTask id="{name}"/>' for name in (a, b, c))
    elements += "".join(
        f'<sequenceFlow id="e{i}" sourceRef="{src}" targetRef="{dest}"/>'
        for i, (src, dest) in enumerate(edges)
    )
    return f'<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" targetNamespace="urn:lab"><process id="{domain}" isExecutable="true"><startEvent id="start"/>{elements}<endEvent id="done"/></process></definitions>'


def spiff(xml, domain):
    parser = BpmnParser()
    parser.add_bpmn_str(xml)
    return parser.get_spec(domain)


def run_spiff(spec):
    w = BpmnWorkflow(spec)
    seen = []
    for _ in range(64):
        w.do_engine_steps()
        if w.is_completed():
            return seen
        ready = sorted((t.task_spec.name, t) for t in w.get_tasks(state=TaskState.READY))
        seen.append([name for name, t in ready])
        for _name, t in ready:
            t.run()
    raise AssertionError("SpiffWorkflow incomplete")


def run_flow(f):
    s = f.start()
    seen = []
    for _ in range(64):
        if s.status == "completed":
            return seen
        tasks = sorted((t["seats"][0], p) for p, t in s.data["active"].items())
        seen.append([name for name, p in tasks])
        for name, p in tasks:
            s = f.apply(s, "vote", now=0, path=p, actor=name, seat=name)
    raise AssertionError("Flowroom incomplete")


def benchmark(domain, parallel):
    xml = corpus(domain, parallel)
    f = Flow.from_bpmn(xml)
    spec = spiff(xml, domain)
    expected = run_flow(f)
    assert expected == run_spiff(spec) == run_flow(Flow.from_bpmn(f.to_bpmn()))
    assert list(map(len, expected)) == ([2, 1] if parallel else [1, 1, 1])
    functions = {
        "flowroom_parse": lambda: Flow.from_bpmn(xml),
        "spiff_parse": lambda: spiff(xml, domain),
        "flowroom_run": lambda: run_flow(f),
        "spiff_run": lambda: run_spiff(spec),
    }
    samples = {name: [] for name in functions}
    for i in range(8):
        for name, fn in list(functions.items())[:: 1 if i % 2 else -1]:
            at = perf_counter()
            for _ in range(100):
                result = fn()
                if name.endswith("_run"):
                    assert result == expected
            if i:
                samples[name].append((perf_counter() - at) * 10000)
    return {
        "xml": xml,
        "trace": expected,
        "samples_us": samples,
        "median_us": {k: median(v) for k, v in samples.items()},
    }


if __name__ == "__main__":
    out = {}
    for d in ("maintenance", "procurement"):
        for parallel in (False, True):
            name = d + ("_parallel" if parallel else "_serial")
            out[name] = benchmark(d, parallel)
            print(name, out[name]["median_us"], flush=True)
    Path("bpmn.json").write_text(json.dumps(out, indent=2))
