"""Loaded only after the standalone lab configures Django."""

from django.db import models, transaction
from viewflow import this
from viewflow.workflow import flow
from viewflow.workflow.models import Process, Task
from viewflow.workflow.status import PROCESS, STATUS

from flowroom import Flow, choose, end, first, quorum, task
from flowroom.django import send, start
from flowroom.models import Instance

ROLES = {
    "maintenance": ("safety", "quality", "audit", "manager"),
    "procurement": ("finance", "director", "compliance", "buyer"),
}


class Journal(models.Model):
    case = models.CharField(max_length=60)
    revision = models.IntegerField()
    actor = models.CharField(max_length=30)
    step = models.CharField(max_length=30)

    class Meta:
        unique_together = ("case", "revision")


class Plain(models.Model):
    key = models.CharField(max_length=60, primary_key=True)
    high = models.BooleanField()
    step = models.CharField(max_length=30)
    votes = models.JSONField(default=list)

    @classmethod
    def advance(cls, case, actor):
        if actor == "desk":
            cls.objects.create(
                key=case.key, high=case.high, step="panel" if case.high else "routine"
            )
            return
        row = cls.objects.select_for_update().get(pk=case.key)
        row.votes.append(actor)
        if row.step == "sign":
            row.step = "completed"
        elif not row.high or len(row.votes) == 2:
            row.step = "sign"
        row.save()

    @classmethod
    def read(cls, case):
        return cls.objects.get(pk=case.key).step


class Approval(flow.Flow):
    start = flow.StartHandle().Next(this.route)
    route = flow.If(lambda a: a.process.data["high"]).Then(this.panel).Else(this.routine)
    routine = flow.Handle().Next(this.sign)
    panel = flow.Handle().Next(this.second)
    second = flow.Handle().Next(this.sign)
    sign = flow.Handle().Next(this.end)
    end = flow.End()


class Viewflow:
    @staticmethod
    def advance(case, actor):
        if actor == "desk":
            Approval.start.run(_process_data={"key": case.key, "high": case.high})
            return
        process = Process.objects.select_for_update().get(data__key=case.key)
        active = Task.objects.get(process=process, status=STATUS.NEW)
        active.flow_task.run(active)

    @staticmethod
    def read(case):
        process = Process.objects.get(data__key=case.key)
        tasks = Task.objects.filter(process=process, status=STATUS.NEW)
        if process.status == PROCESS.DONE:
            assert not tasks.exists()
            return "completed"
        name = tasks.get().flow_task.name
        return "panel" if name == "second" else name


class Flowroom:
    @staticmethod
    def advance(case, actor):
        a, b, c, last = ROLES[case.domain]
        if actor == "desk":
            graph = Flow(
                case.domain,
                1,
                "route",
                route=choose("high", "panel", "routine"),
                routine=task(first(a, b), "sign"),
                panel=task(quorum(2, a, b, c), "sign"),
                sign=task(first(last), "done"),
                done=end(),
            )
            start(case.key, graph, actor=actor, now=0, high=case.high)
            return
        row = Instance.objects.get(pk=case.key)
        send(
            case.key,
            "vote",
            actor=actor,
            authorize=lambda *_: True,
            key=actor,
            expected=row.revision,
            now=row.revision,
            path=next(iter(row.state["active"])),
            seat=actor,
        )

    @staticmethod
    def read(case):
        state = Instance.objects.get(pk=case.key).state
        if state["status"] == "completed":
            assert not state["active"]
            return "completed"
        (step,) = state["active"]
        return step


def exercise(adapter, case):
    key = adapter.__name__ + "-" + case.key
    actors = ("desk", *case.actors)
    for revision, actor in enumerate(actors, 1):
        if revision == 2:
            with transaction.atomic(durable=True):
                adapter.advance(case, actor)
                Journal.objects.create(
                    case=key, revision=revision, actor=actor, step=adapter.read(case)
                )
                transaction.set_rollback(True)
            assert adapter.read(case) == case.expected[0]
            assert Journal.objects.filter(case=key).count() == 1
        with transaction.atomic(durable=True):
            if revision > 1:
                step = adapter.read(case)
                roles = ROLES[case.domain]
                eligible = {"routine": roles[:2], "panel": roles[:3], "sign": roles[3:]}[step]
                if (
                    actor not in eligible
                    or Journal.objects.filter(case=key, actor=actor).exists()
                ):
                    raise PermissionError(actor)
            adapter.advance(case, actor)
            Journal.objects.create(
                case=key, revision=revision, actor=actor, step=adapter.read(case)
            )
        actual = adapter.read(case)
        assert actual == case.expected[revision - 1], (key, revision, actual)
    trace = list(
        Journal.objects.filter(case=key).order_by("revision").values_list("actor", "step")
    )
    assert trace == list(zip(actors, case.expected, strict=True))
    return trace
