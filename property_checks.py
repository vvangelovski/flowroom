"""Optional Pytest and Hypothesis exercises."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from flowroom import Conflict, Scenario, Store
from flowroom.cli import simulate
from flowroom.samples import example

pytest_plugins = ["flowroom.pytest_plugin"]


@pytest.fixture(params=["maintenance", "procurement"])
def domain_case(request):
    return Scenario(example(request.param)).given(high=True)


def test_clock(domain_case):
    domain_case.advance(days=1).expect("escalate")


@given(
    st.sampled_from(["maintenance", "procurement"]),
    st.permutations((0, 1, 2)),
    st.integers(0, 86399),
)
@settings(max_examples=120, derandomize=True, deadline=None)
def test_generated(domain, order, now):
    model = example(domain)
    seats = model.document["nodes"]["panel"]["seats"]
    sim = Scenario(model).given(high=True).advance(seconds=now)
    with Store() as db:
        db.start("case", model, high=True)
        for i, index in enumerate(order[:2]):
            sim.approve(seats[index], by=str(index))
            args = sim.steps[-1] | {"key": str(i), "expected": 1 + i}
            assert db.send("case", **args) == db.send("case", **args) == sim.state
            with pytest.raises(Conflict):
                db.send("case", **(args | {"key": "late"}))
        assert simulate(sim.export())[-1] == db.replay("case").data
        assert db.get("case").pending == ("sign",)


@given(
    st.lists(st.integers(-1000000, 1000000), min_size=1, max_size=24),
    st.integers(1, 8),
    st.integers(0, 10),
)
@settings(max_examples=120, derandomize=True, deadline=None)
def test_compaction(values, interval, retain):
    from flowroom import Flow, end, events
    from flowroom.storage import expand_history

    f = Flow("stream", 1, "q", q=events(change="q", quit="d"), d=end())
    with Store() as db:
        db.start("r", f, nameplate="xyz" * 500)
        for i, x in enumerate(values, 1):
            db.send(
                "r",
                "signal",
                event="change",
                value=x,
                key=str(i),
                path="q",
                token=i,
                expected=i,
                now=i,
            )
        rows = db.history("r")
        db.compaction_plan("r", checkpoint_every=interval, retain_latest=retain).execute(db)
        assert db.history("r") == rows
        expand_history(db, "r")
        assert db.history("r") == rows


@given(st.integers(1, 60), st.integers(0, 120), st.sampled_from(["a", "b"]))
@settings(max_examples=120, derandomize=True, deadline=None)
def test_signal_deadline(timeout, now, name):
    from flowroom import Flow, end, events

    f = Flow("race", 1, "q", q=events(a="d", b="d", timeout=timeout, expired="d"), d=end())
    cmd = {"action": "signal", "path": "q", "event": name, "token": 1, "now": now}
    if now >= timeout:
        with pytest.raises(Conflict):
            f.apply(f.start(), **cmd)
    else:
        assert f.apply(f.start(), **cmd).status == "completed"


def test_plugin(flow_store, scenario):
    from flowroom.samples import example

    flow = example("maintenance")
    assert flow_store.start("pump", flow, high=False) == scenario(flow).given(high=False).state
