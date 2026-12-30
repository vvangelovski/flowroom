"""Generated profile corpus plus independent hand-authored interchange fixtures."""

from unittest import TestCase

from flowroom import (
    Conflict,
    Flow,
    Scenario,
    call,
    choose,
    delay,
    effect,
    end,
    events,
    first,
    quorum,
    task,
    wait,
)
from flowroom.notation import B, compatibility, diagram, waypoints


def process(tag, more=""):
    return f'<definitions xmlns="{B[1:-1]}"><process id="p"><startEvent id="s"/>{tag}<endEvent id="d"/><sequenceFlow id="a" sourceRef="s" targetRef="q"/><sequenceFlow id="b" sourceRef="q" targetRef="d"/></process>{more}</definitions>'


def race(t):
    return Flow(
        "auction",
        1,
        "offer",
        offer=events(timeout=t, expired="gone", accept="order", decline="gone"),
        order=task(first("buyer"), "gone"),
        gone=end(),
    )


def notice(t):
    return Flow(
        "notice",
        1,
        "review",
        review=task(first("boss"), "done", timeout=t, expired="alert") | {"remind": True},
        alert=task(first("op"), "done"),
        done=end(),
    )


def failure(t):
    return Flow(
        "payment",
        1,
        "pay",
        pay=effect("send", "done", attempts=t) | {"error": "refund", "escalation": "help"},
        refund=task(first("finance"), "done"),
        help=task(first("lead"), "done"),
        done=end(),
    )


class Interchange(TestCase):
    def test_late_signal(self):
        with self.assertRaises(Conflict):
            Scenario(race(5)).given().send(
                "signal", now=5, event="accept", path="offer", token=1
            )

    def test_wrong_signal(self):
        with self.assertRaises(Conflict):
            Scenario(race(5)).given().send("signal", event="approve", path="offer", token=1)

    def test_timer_wins(self):
        Scenario(race(2)).given().advance(seconds=2).assert_completed()

    def test_dropped_signal(self):
        with self.assertRaises(Conflict):
            Scenario(race(2)).given().advance(seconds=2).send(
                "signal", event="accept", path="offer", token=1
            )

    def test_winner(self):
        Scenario(race(3)).given().send(
            "signal", event="accept", path="offer", token=1, value=9
        ).expect("order").approve("buyer", by="Ada").assert_completed()

    def test_empty_race(self):
        with self.assertRaises(Conflict):
            Flow("x", 1, "r", r=events(a="d"), d=end())

    def test_reminder_original_first(self):
        Scenario(notice(1)).given().advance(seconds=2).approve("boss", by="a").expect(
            "alert"
        ).approve("op", by="b").assert_completed()

    def test_reminder_branch_first(self):
        Scenario(notice(1)).given().advance(seconds=2).approve("op", by="a").expect(
            "review"
        ).advance(days=1).approve("boss", by="b").assert_completed()

    def test_cancel_reminder(self):
        Scenario(notice(2)).given().approve("boss", by="b").advance(days=1).assert_completed()

    def test_nested_reminder(self):
        with self.assertRaises(Conflict):
            Flow("x", 1, "p", p=call(notice(2), "d"), d=end())

    def test_boundary_lease(self):
        s = Scenario(failure(1)).given().send("claim", token=1, path="pay", seconds=3)
        for args in [
            {"route": "missing", "lease": 2},
            {"route": "error", "lease": 1},
            {"route": "error", "lease": 2, "now": 3},
        ]:
            with self.assertRaises(Conflict):
                s.send("throw", path="pay", token=1, **args)
        s.send("throw", path="pay", token=1, lease=2, route="escalation").expect("help")
        self.assertFalse(s.state.data["undo"])

    def test_waypoints(self):
        routes = {"_edge1": ((0, 5), (12, 6))}
        xml = diagram(race(4), {"offer": (3, 5, 6, 7)}, routes)
        self.assertEqual(waypoints(xml), routes)

    def test_bad_line(self):
        for key, line in [
            ("_edge1", [(1, 1)]),
            ("bogus", [(1, 2), (2, 3)]),
            ("_edge1", [(1, 2), (2, float("nan"))]),
        ]:
            with self.assertRaises(Conflict):
                diagram(notice(1), {}, {key: line})

    def test_reused_child(self):
        child = '<process id="other"><startEvent id="cs"/><userTask id="human"/><endEvent id="cd"/><sequenceFlow id="ca" sourceRef="cs" targetRef="human"/><sequenceFlow id="cb" sourceRef="human" targetRef="cd"/></process>'
        xml = process(
            '<callActivity id="q" calledElement="other"/><callActivity id="q2" calledElement="other"/><sequenceFlow id="link" sourceRef="q" targetRef="q2"/>',
            child,
        ).replace('id="b" sourceRef="q"', 'id="b" sourceRef="q2"')
        Scenario(Flow.from_bpmn(xml)).given().approve("human", by="a").approve(
            "human", by="b"
        ).assert_completed()
        self.assertFalse(
            compatibility(
                xml.replace(
                    '<userTask id="human"/>', '<callActivity id="human" calledElement="other"/>'
                )
            )["accepted"]
        )

    def test_reject_ambiguous(self):
        for xml in [
            race(2).to_bpmn().replace('"decline"', '"accept"'),
            failure(1)
            .to_bpmn()
            .replace("errorEventDefinition", 'errorEventDefinition errorRef="id"'),
            notice(2).to_bpmn().replace('cancelActivity="false"', 'cancelActivity="maybe"'),
        ]:
            self.assertFalse(compatibility(xml)["accepted"])


def fixture(family, i):
    if family == "race":
        return race(i), {}
    if family == "reminder":
        return notice(i), {}
    if family == "throw":
        return failure(i), {}
    if family == "child":
        return Flow("parent", 1, "p", p=call(race(i), "d"), d=end()), {}
    if family in ("sequential", "parallel"):
        flag = str(family == "sequential").lower()
        xml = process(
            f'<userTask id="q"><multiInstanceLoopCharacteristics isSequential="{flag}"><loopCardinality>{i}</loopCardinality></multiInstanceLoopCharacteristics></userTask>'
        )
        f = Flow.from_bpmn(xml)
        assert len(f.start().pending) == (1 if flag == "true" else i)
        return f, {}
    if family == "quorum":
        return Flow(
            "approve",
            1,
            "q",
            q=task(quorum(i, *[f"team{k}" for k in range(i + 1)]), "d"),
            d=end(),
        ), {}
    if family == "decision":
        return Flow(
            "switch", 1, "q", q=choose("flag", "timer", "d"), timer=delay(i, "d"), d=end()
        ), {"flag": bool(i % 2)}
    if family == "receipt":
        return Flow(
            "notify", 1, "q", q=wait("receipt", "d", timeout=i, expired="d"), d=end()
        ), {}
    return Flow("send", 1, "q", q=effect("send", "d", undo="revoke", attempts=i), d=end()), {}


def check(family, i):
    def run(self):
        original, facts = fixture(family, i)
        model = Flow.from_bpmn(original.to_bpmn())
        self.assertEqual(original.document, model.document)
        a = Scenario(original).given(**facts)
        b = Scenario(model).given(**facts)
        for _ in range(40):
            self.assertEqual(a.state, b.state)
            if a.state.status == "completed":
                break
            path = a.state.pending[0]
            t = a.state.data["active"][path]
            for s in (a, b):
                if t["kind"] == "effect":
                    if family == "throw":
                        s.send("claim", path=path, token=t["token"], seconds=5).send(
                            "throw",
                            path=path,
                            token=t["token"],
                            lease=s.state.revision,
                            route="error" if i % 2 else "escalation",
                        )
                    else:
                        s.deliver(path)
                elif t["kind"] == "events":
                    s.send(
                        "signal",
                        event="accept" if i % 2 else "decline",
                        token=t["token"],
                        path=path,
                    )
                elif t["kind"] == "wait":
                    s.signal(path, True)
                elif t["kind"] == "delay" or t.get("due"):
                    s.advance(seconds=i)
                else:
                    seat = next(x for x in t["seats"] if x not in t["votes"])
                    s.approve(seat, by=seat, path=path)
        a.assert_completed()
        b.assert_completed()

    return run


class Corpus(TestCase):
    pass


for family in (
    "race",
    "reminder",
    "throw",
    "child",
    "sequential",
    "parallel",
    "quorum",
    "decision",
    "receipt",
    "send",
):
    for i in range(1, 11):
        setattr(Corpus, f"test_{family}_{i}", check(family, i))


class Instances(TestCase):
    def test_early_quorum(self):
        from flowroom import instances

        f = Flow("board", 1, "q", q=instances(first("lead"), 3, "d", complete=2), d=end())
        xml = f.to_bpmn()
        self.assertEqual(f.document, Flow.from_bpmn(xml).document)
        s = Scenario(f).given()
        for i in range(2):
            s.approve("lead", by=str(i), path=f"q/item{i}/review")
        s.assert_completed()
        self.assertFalse(
            compatibility(xml.replace("nrOfCompletedInstances", "unsupported"))["accepted"]
        )
        self.assertFalse(compatibility(xml.replace("&gt;= 2", "&gt;= 4"))["accepted"])

    def test_sequential_limit(self):
        from flowroom import instances

        f = Flow(
            "board",
            1,
            "q",
            q=instances(first("lead"), 3, "d", complete=1, sequential=True),
            d=end(),
        )
        Scenario(f).given().approve("lead", by="a").assert_completed()
