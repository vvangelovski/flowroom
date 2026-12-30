"""Regression suite for both generations of the Django API."""

import unittest
from dataclasses import replace
from types import SimpleNamespace

from django_demo import call_command
from flowroom import Flow, end, first, task
from flowroom.django import send, start
from flowroom.models import Actor, Review
from flowroom.runtime import Command, Conflict, Runtime


class Rules:
    @staticmethod
    def definition(domain, w):
        return {"version": w}

    @staticmethod
    def decide(domain, p, facts):
        return {"route": "repair", "table": {"version": p}, "facts": facts}

    @staticmethod
    def roles(doc, route):
        return ["safety", "quality"]

    @staticmethod
    def lock(review):
        return SimpleNamespace(revision=4)

    @staticmethod
    def authorize(obj, actor):
        pass

    @staticmethod
    def finish(obj, votes):
        obj.revision += 1

    @staticmethod
    def send_back(obj, actor, data):
        if not data:
            raise ValueError("Reason required")
        return "returned"


class DjangoTests(unittest.TestCase):
    def test_declared_workflow(self):
        from django.contrib.admin import AdminSite, ModelAdmin
        from django.core.checks.registry import registry
        from django.test import RequestFactory

        from flowroom.django import Workflow, action, approval
        from flowroom.graph import Conflict as Invalid

        class Hire(Workflow[Actor]):
            model = Actor
            finance = approval("finance")
            director = approval("director", when=lambda a: a.role == "lead")

            @action
            def finish(self, obj):
                obj.role += "!"
                obj.save()

            @staticmethod
            def authorize(actor, row, request):
                return actor == "Ada"

        self.assertFalse(Hire.check())
        registered = Hire.register_checks()
        self.assertEqual(registered(), [])
        self.addCleanup(registry.registered_checks.discard, registered)
        who = Actor.objects.create(name="hirer", role="lead")
        self.assertRaises(PermissionError, Hire.start, who, actor="bad", now=0)
        initial = Hire.start(who, actor="Ada", now=0)
        self.assertIn("finance", initial.explain())
        self.assertRaises(Invalid, initial.execute, actor="Ada", key="x", now=1)
        self.assertEqual(Hire.resume(who), initial)
        badge = Hire.admin_filter()
        m = ModelAdmin(Actor, AdminSite())
        request = RequestFactory().get("/")
        for params, num in (({}, Actor.objects.count()), ({"flowroom_seat": ["finance"]}, 1)):
            filtered = badge(request, params, Actor, m)
            self.assertEqual(filtered.queryset(request, Actor.objects.all()).count(), num)
        args = {"actor": "Ada", "key": "a", "now": 1, "seat": "finance"}
        middle = initial.approve(**args)
        self.assertEqual(initial.approve(**args), middle)
        self.assertEqual(middle.state.pending, ("director",))
        job = middle.approve(actor="Ada", seat="director", now=2, key="b")
        self.assertRaises(PermissionError, job.execute, actor="bad", key="c", now=3)
        final = job.execute(actor="Ada", key="c", now=3)
        self.assertEqual(job.execute(actor="Ada", key="c", now=3), final)
        self.assertEqual(final.state.status, "completed")
        who.refresh_from_db()
        self.assertEqual(who.role, "lead!")
        other = Actor.objects.create(name="other", role="junior")
        self.assertEqual(
            Hire.start(other, actor="Ada", now=0).approve(**args).state.pending, ("finish",)
        )

        class Bad(Workflow):
            model = Actor

        self.assertEqual(Bad.check()[0].id, "flowroom.E001")
        self.assertFalse(Bad.authorize("a", None, {}))

    def test_declared_rollback(self):
        from flowroom.django import Workflow, action

        class Fail(Workflow[Actor]):
            model = Actor

            @staticmethod
            def authorize(*args):
                return True

            @action
            def fail(self, obj):
                obj.role = "failed"
                obj.save()
                raise RuntimeError

        who = Actor.objects.create(name="rollback", role="ok")
        job = Fail.start(who, actor="x", now=0)
        self.assertRaises(RuntimeError, job.execute, actor="x", now=1, key="k")
        who.refresh_from_db()
        self.assertEqual(who.role, "ok")
        self.assertEqual(Fail.resume(who), job)

    def test_upgrade(self):
        from flowroom.models import Assignment
        from flowroom.samples import example

        f = example()
        g = Flow.load(f.document | {"version": 2})
        start("upgrade", f, actor="a", now=0, high=True)
        ids = list(
            Assignment.objects.filter(instance_id="upgrade").values_list("pk", flat=True)
        )
        receipt = send(
            "upgrade",
            "upgrade",
            actor="owner",
            authorize=lambda *args: True,
            key="move",
            expected=1,
            now=2,
            target=g,
            policy=f.upgrade_to(g).policy(),
            reason="test",
        )
        self.assertEqual(receipt.data["version"], 2)
        self.assertEqual(
            ids,
            list(Assignment.objects.filter(instance_id="upgrade").values_list("pk", flat=True)),
        )

    def test_authority(self):
        from flowroom.samples import example

        start("permissions", example(), actor="staff", now=0, high=True)
        allowed = {"a", "b", "op"}

        def act(action, actor, seat, i, **kw):
            return send(
                "permissions",
                action,
                actor=actor,
                authorize=lambda who, row, req: who in allowed,
                key=str(i),
                expected=i,
                now=i,
                path="panel",
                seat=seat,
                **kw,
            )

        act("assign", "a", "audit", 1, reason="take")
        self.assertRaises(
            PermissionError, act, "delegate", "a", "audit", 2, to="lost", reason="shift"
        )
        act("delegate", "a", "audit", 2, to="b", reason="shift")
        self.assertRaises(ValueError, act, "vote", "a", "audit", 3)
        act("vote", "b", "audit", 3)
        allowed.remove("b")
        self.assertRaises(PermissionError, act, "vote", "a", "quality", 4)
        act("withdraw", "op", "audit", 4, reason="left")
        act("vote", "a", "quality", 5)
        self.assertEqual(act("vote", "op", "audit", 6).pending, ("sign",))

    @classmethod
    def setUpClass(cls):
        call_command("migrate", verbosity=0)
        for name, role in [("a", "safety"), ("b", "quality"), ("op", "operator")]:
            Actor.objects.create(name=name, role=role)

    def setUp(self):
        self.r = Review.objects.create(
            domain="repairs",
            subject=1,
            title="press",
            definition={"version": 1},
            policy=1,
            decision=Rules.decide("repairs", 1, {}),
        )
        self.engine = Runtime(Rules, lambda _: Rules)

    def test_desk_api(self):
        from itertools import count

        from django.test import RequestFactory

        from flowroom.django import desk_urls

        store = Flow(
            "deskform", 1, "q", q=task(first("lead"), "d", timeout=5, expired="d"), d=end()
        )
        start("form50", store, actor="x", now=0)
        clock = count(0)
        listing, vote = [
            pattern.callback
            for pattern in desk_urls(
                authorize=lambda actor, row, cmd: actor == "Ada" and cmd["now"] < 6,
                identity=lambda req: req.headers.get("X-Actor"),
                clock=lambda: next(clock),
            )
        ]
        factory = RequestFactory()
        self.assertEqual(listing(factory.get("/"), "lead").status_code, 403)
        self.assertIn(b"form50", listing(factory.get("/", HTTP_X_ACTOR="Ada"), "lead").content)
        self.assertNotIn(
            b"form50", listing(factory.get("/", HTTP_X_ACTOR="Ben"), "lead").content
        )
        data = {"key": "vote", "path": "q", "seat": "lead", "expected": 1}
        self.assertEqual(vote(factory.post("/", data), "form50").status_code, 403)

        def submit(actor="Ada", fields=data):
            request = factory.post("/", fields, HTTP_X_ACTOR=actor)
            request._dont_enforce_csrf_checks = True
            return vote(request, "form50").status_code

        self.assertEqual(submit(""), 403)
        self.assertEqual(submit(fields={}), 400)
        self.assertEqual(submit("Ben"), 403)
        self.assertEqual(submit(fields=data | {"expected": 2}), 409)
        self.assertEqual(submit(), 200)
        self.assertEqual(submit(), 200)
        self.assertEqual(submit(), 403)

    def test_inbox_page(self):
        import json

        from django.test import RequestFactory

        from flowroom.django import desk_urls

        flow = Flow(
            "desk55", 1, "q", q=task(first("operator"), "d", timeout=5, expired="d"), d=end()
        )
        for i in range(101):
            start(f"page{i}", flow, actor="a", now=0)
        times = iter([0, 5])
        listing = desk_urls(
            authorize=lambda *args: True, identity=lambda req: "Ada", clock=lambda: next(times)
        )[0].callback
        request = RequestFactory().get("/")
        self.assertEqual(len(json.loads(listing(request, "operator").content)["tasks"]), 100)
        self.assertEqual(json.loads(listing(request, "operator").content)["tasks"], [])

    def cmd(self, actor="a", action="approve", key="first", **data):
        self.r.refresh_from_db()
        return Command.for_review(self.r, actor=actor, action=action, key=key, **data)

    def test_review(self):
        run = self.engine.execute
        self.assertRaises(TypeError, run, None)
        self.assertRaises(Conflict, run, self.cmd("unknown"))
        self.assertRaises(Conflict, run, self.cmd("op", "reset"))
        self.assertRaises(Conflict, run, self.cmd("a", "reset"))
        self.assertRaises(Conflict, run, self.cmd("a", "other"))
        self.assertRaises(Conflict, run, self.cmd("a", "return"))
        cmd = self.cmd()
        self.assertEqual(run(cmd), run(cmd))
        self.assertRaises(Conflict, run, self.cmd("b"))
        self.assertRaises(Conflict, run, self.cmd(key="twice"))
        self.assertRaises(Conflict, run, replace(self.cmd(key="future"), revision=99))
        self.assertRaises(Conflict, run, replace(self.cmd(key="stale"), generation=0))
        Actor.objects.filter(name="a").update(active=False)
        try:
            self.assertRaises(Conflict, run, self.cmd("b", key="closed"))
        finally:
            Actor.objects.filter(name="a").update(active=True)
        self.assertEqual(run(self.cmd("b", key="closed")).snapshot["state"], "closed")

    def test_migrate(self):
        run = self.engine.execute
        run(self.cmd())
        run(self.cmd("op", "reset", "clear"))
        self.cmd()
        self.assertRaises(Conflict, run, self.cmd("op", "migrate", "bad"))
        self.assertRaises(
            ValueError,
            self.engine.preview,
            self.r,
            workflow=True,
            policy=2,
            actor="op",
            key="bad",
        )
        move = self.engine.preview(self.r, workflow=2, policy=2, actor="op", key="new").command
        self.assertRaises(
            Conflict, run, replace(move, data={"plan": move.data["plan"] | {"old": []}})
        )
        self.assertRaises(
            Conflict,
            run,
            replace(
                move,
                data={
                    "plan": {
                        "definition": {"version": False},
                        "decision": {"table": {"version": 1}},
                    }
                },
            ),
        )
        self.assertEqual(run(move).snapshot["policy"], 2)
        self.assertEqual(
            run(self.cmd("op", "return", "back", reason="x")).snapshot["state"], "returned"
        )

    def test_new_migration(self):
        def policy(v):
            return Flow("orders", v, "review", review=task(first("buyer"), "done"), done=end())

        start("new", policy(1), actor="op", now=0)
        s = send(
            "new",
            "migrate",
            actor="op",
            authorize=lambda *_: True,
            key="move",
            now=1,
            path="review",
            target=policy(2),
            reason="updated",
            expected=1,
        )
        self.assertEqual(s.data["version"], 2)


if __name__ == "__main__":
    unittest.main()
