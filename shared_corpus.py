"""504 generated structured BPMN cases. Compare task sets at every human wait."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter_ns

from bpmn_lab import Flow, run_flow, run_spiff, spiff


def fixture(domain, width, rounds, sign):
    elements = ['<startEvent id="start"/>', '<endEvent id="done"/>']
    edges = []
    expected = []
    current = "start"
    # Keep every M50 case. Bound the product of fan-outs on deeper graphs.
    peak = width
    for i in range(rounds):
        width = peak if peak**rounds <= 3125 or i in (0, rounds - 1) else 1
        if width > 1:
            fork = f"split{i}"
            merge = f"merge{i}"
            elements.extend(f'<parallelGateway id="{name}"/>' for name in (fork, merge))
            edges.append((current, fork))
            current = fork
        names = [f"{domain}_gate{i}_seat{j}" for j in range(width)]
        expected.append(sorted(names))
        for name in names:
            elements.append(f'<userTask id="{name}"/>')
            edges.append((current, name))
            if width > 1:
                edges.append((name, merge))
        current = merge if width > 1 else names[0]
    if sign:
        elements.append('<userTask id="sign"/>')
        edges.append((current, "sign"))
        expected.append(["sign"])
        current = "sign"
    edges.append((current, "done"))
    elements.extend(
        f'<sequenceFlow id="e{i}" sourceRef="{a}" targetRef="{b}"/>'
        for i, (a, b) in enumerate(edges)
    )
    xml = f'<definitions xmlns="http://www.omg.org/spec/BPMN/20100524/MODEL" targetNamespace="urn:lab"><process id="{domain}" isExecutable="true">{"".join(elements)}</process></definitions>'
    return xml, expected


def run(domain):
    records = []
    for width in range(1, 15):
        print(domain, width, flush=True)
        for depth in range(1, 10):
            for final in (False, True):
                xml, expected = fixture(domain, width, depth, final)
                model = Flow.from_bpmn(xml)
                spec = spiff(xml, domain)
                assert run_flow(Flow.from_bpmn(model.to_bpmn())) == expected
                samples = {"flowroom": [], "spiff": []}
                for i in range(9):
                    for label in list(samples)[:: 1 if i % 2 else -1]:
                        start = perf_counter_ns()
                        result = run_flow(model) if label == "flowroom" else run_spiff(spec)
                        elapsed = perf_counter_ns() - start
                        assert result == expected
                        if i:
                            samples[label].append(elapsed / 1000)
                records.append(
                    {
                        "width": width,
                        "rounds": depth,
                        "sign": final,
                        "trace": expected,
                        "samples_us": samples,
                    }
                )
    print(
        domain,
        {
            k: median(median(row["samples_us"][k]) for row in records)
            for k in ("flowroom", "spiff")
        },
    )
    return records


if __name__ == "__main__":
    assert __debug__
    Path("shared.json").write_text(
        json.dumps({k: run(k) for k in ("maintenance", "procurement")}, indent=2)
    )
