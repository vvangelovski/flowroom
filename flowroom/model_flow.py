"""Optional Django binding. Applications own authorization and HTTP identity."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import ClassVar

from django.core import checks
from django.db import models, transaction

from .graph import Flow, Snapshot, choose, dump, effect, end, require, task
from .models import Instance
from .stages import everyone


@dataclass(frozen=True)
class Approval:
    seats: tuple[str, ...]
    when: Callable | None


def approval(*seats: str, when=None) -> Approval:
    everyone(*seats)
    return Approval(seats, when)


@dataclass(frozen=True)
class Action:
    handler: Callable


def action(handler: Callable) -> Action:
    """A same-database effect. The handler must perform only transactional writes."""
    return Action(handler)


@dataclass(frozen=True)
class ModelCase:
    workflow: type[Workflow]
    key: str
    state: Snapshot

    def explain(self) -> str:
        return self.state.explain()

    def approve(self, *, actor: str, seat: str, key: str, now: int) -> ModelCase:
        from .django import send

        require(len(self.state.pending) == 1, "Expected a single approval")
        s = send(
            self.key,
            "vote",
            actor=actor,
            authorize=self.workflow.authorize,
            key=key,
            expected=self.state.revision,
            now=now,
            path=self.state.pending[0],
            seat=seat,
        )
        return ModelCase(self.workflow, self.key, s)

    @transaction.atomic
    def execute(self, *, actor: str, now: int, key: str) -> ModelCase:
        from .django import send

        row = Instance.objects.select_for_update().get(pk=self.key)
        require(row.definition == self.workflow.build().document, "Wrong handler version")
        require(
            len(self.state.pending) == 1 and key.strip() and len(key) <= 114,
            "Expected a pending action and key",
        )
        path = self.state.pending[0]
        token = self.state.data["active"][path]["token"]
        spec = self.workflow.steps()[path]
        require(isinstance(spec, Action), "Expected an action")
        command = {
            "actor": actor,
            "authorize": self.workflow.authorize,
            "now": now,
            "path": path,
            "token": token,
        }
        claimed = send(
            self.key,
            "claim",
            expected=self.state.revision,
            key=key + "/claim",
            seconds=60,
            **command,
        )
        if row.revision == self.state.revision:
            obj = self.workflow.model._default_manager.select_for_update().get(
                pk=row.state["facts"]["object_pk"]
            )
            spec.handler(self.workflow(), obj)
        result = send(
            self.key,
            "ack",
            expected=claimed.revision,
            lease=claimed.revision,
            key=key + "/ack",
            **command,
        )
        return ModelCase(self.workflow, self.key, result)


class Workflow[T: models.Model]:
    model: ClassVar[type[models.Model]]
    version: ClassVar[int] = 1

    @staticmethod
    def authorize(actor, row, request) -> bool:
        return False

    @classmethod
    def steps(cls):
        return {k: v for k, v in vars(cls).items() if isinstance(v, (Approval, Action))}

    @classmethod
    def build(cls) -> Flow:
        steps = cls.steps()
        require(
            steps and "finished" not in steps and not any(n.startswith("when_") for n in steps),
            "Missing stages or reserved name",
        )
        nodes = {"finished": end()}
        target = "finished"
        for name, item in reversed(list(steps.items())):
            if isinstance(item, Approval):
                nodes[name] = task(everyone(*item.seats), target)
                target = name
                if item.when is not None:
                    target = "when_" + name
                    nodes[target] = choose(target, name, nodes[name]["then"])
            else:
                nodes[name] = effect(name, target)
                target = name
        return Flow(
            cls.model._meta.label_lower.replace(".", "_") + "_" + cls.__name__,
            cls.version,
            target,
            **nodes,
        )

    @classmethod
    @transaction.atomic
    def start(cls, obj: T, *, actor: str, now: int) -> ModelCase:
        from .django import start

        require(
            isinstance(obj, cls.model) and not obj._state.adding and obj.pk is not None,
            "Supply a saved model",
        )
        current = cls.model._default_manager.select_for_update().get(pk=obj.pk)
        if not cls.authorize(actor, current, {"action": "start", "now": now}):
            raise PermissionError("Start denied")
        f = cls.build()
        key = f"{f.name}:{obj.pk}"
        require(len(key) <= 120, "Case key too long")
        facts = {
            "when_" + name: item.when(current)
            for name, item in cls.steps().items()
            if isinstance(item, Approval) and item.when is not None
        }
        require(all(type(x) is bool for x in facts.values()), "Expected boolean conditions")
        s = start(key, f, actor=actor, now=now, object_pk=str(obj.pk), **facts)
        return ModelCase(cls, key, s)

    @classmethod
    def cases(cls, *, seat: str | None = None):
        qs = Instance.objects.filter(definition__name=cls.build().name)
        return qs if seat is None else qs.filter(assignment__seat=seat).distinct()

    @classmethod
    def resume(cls, obj: T) -> ModelCase:
        f = cls.build()
        row = cls.cases().get(pk=f"{f.name}:{obj.pk}")
        require(
            isinstance(obj, cls.model) and row.definition == f.document,
            "Wrong model or version",
        )
        return ModelCase(cls, row.pk, Snapshot(dump(row.state)))

    @classmethod
    def check(cls, **kwargs):
        try:
            cls.build()
        except (TypeError, AttributeError, ValueError) as exc:
            return [checks.Error(str(exc), obj=cls, id="flowroom.E001")]
        return []

    @classmethod
    def register_checks(cls):
        return checks.register(checks.Tags.models)(lambda **kwargs: cls.check(**kwargs))

    @classmethod
    def admin_filter(cls):
        from django.contrib.admin import SimpleListFilter

        class Pending(SimpleListFilter):
            title = "Workflow seat"
            parameter_name = "flowroom_seat"

            def lookups(self, request, model_admin):
                return [
                    (s, s)
                    for s in sorted(
                        {
                            s
                            for item in cls.steps().values()
                            if isinstance(item, Approval)
                            for s in item.seats
                        }
                    )
                ]

            def queryset(self, request, queryset):
                if self.value():
                    keys = cls.cases(seat=self.value()).values_list("key", flat=True)
                    from django.db.models.functions import Cast, Concat

                    return queryset.alias(
                        flowroom_id=Concat(
                            models.Value(cls.build().name + ":"),
                            Cast("pk", output_field=models.TextField()),
                            output_field=models.TextField(),
                        )
                    ).filter(flowroom_id__in=keys)
                return queryset

        return Pending
