"""Optional Django integration. Supply a trusted authorization function."""

from django.db import models, transaction

from .graph import Flow, Snapshot, dump, require
from .model_flow import ModelCase as ModelCase
from .model_flow import Workflow as Workflow
from .model_flow import action as action
from .model_flow import approval as approval
from .models import Assignment, Entry, Instance
from .store import inbox_rows


def inbox(seat):
    return (
        Assignment.objects.filter(seat=seat)
        .order_by("due", "instance_id", "path")
        .values("instance_id", "path", "due", "instance__revision")
    )


def _save(row, key, actor, request, s):
    old = set() if request["action"] == "start" else set(inbox_rows(Snapshot(dump(row.state))))
    new = set(inbox_rows(s))
    row.state = s.data
    row.revision = s.revision
    row.due = s.due
    if request["action"] != "start":
        row.save()
    Entry.objects.create(
        instance=row, key=key, revision=s.revision, request=request, result=s.data, actor=actor
    )
    if old - new:
        from django.db.models import Q

        retired = Q()
        for path, seat, _ in old - new:
            retired |= Q(path=path, seat=seat)
        Assignment.objects.filter(retired, instance=row).delete()
    Assignment.objects.bulk_create(
        [Assignment(instance=row, path=p, seat=k, due=d) for p, k, d in new - old]
    )
    return s


@transaction.atomic
def start(run, flow, *, actor, now, **facts):
    require(actor.strip() and run.strip(), "Supply identity and case")
    s = flow.start(now=now, **facts)
    row = Instance.objects.create(
        key=run, definition=flow.document, state=s.data, revision=1, due=s.due
    )
    return _save(row, "start", actor, {"facts": facts, "now": now, "action": "start"}, s)


@transaction.atomic
def send(run, action, *, actor, authorize, key, expected, now, target=None, **args):
    require(
        actor.strip() and key.strip() and type(expected) is int and action != "start",
        "Invalid command",
    )
    row = Instance.objects.select_for_update().get(pk=run)
    if action in ("vote", "assign", "delegate", "release", "withdraw"):
        args["actor"] = actor
    request = {
        "action": action,
        "expected": expected,
        "now": now,
        "args": args,
        "target": target.document if target else None,
    }
    if action == "delegate" and not authorize(
        args["to"],
        row,
        request
        | {
            "action": "vote",
            "args": {"seat": args["seat"], "path": args["path"], "actor": args["to"]},
        },
    ):
        raise PermissionError("Delegate denied")
    if not authorize(actor, row, request):
        raise PermissionError("Access denied")
    prior = Entry.objects.filter(instance=row, key=key).first()
    if prior:
        require(
            prior.actor == actor and dump(prior.request) == dump(request), "Command conflict"
        )
        return Snapshot(dump(prior.result))
    require(row.revision == expected, "Stale revision")
    flow = Flow.load(row.definition)
    current = Snapshot(dump(row.state))
    if action == "vote":
        active = row.state["active"].get(args.get("path"), {})
        for seat, voter in active.get("votes", {}).items():
            prior_vote = request | {"args": args | {"seat": seat, "actor": voter}}
            if not authorize(voter, row, prior_vote):
                raise PermissionError("Prior vote revoked")
    if action == "upgrade":
        from .upgrade import Upgrade

        require(
            target is not None and args.get("reason", "").strip(), "Supply target and reason"
        )
        s = Upgrade(flow, target, **args["policy"]).convert(current, now)
        row.definition = target.document
    elif action == "migrate":
        require(target is not None, "Supply target")
        s = flow.migrate(current, target, now=now, **args)
        row.definition = target.document
    else:
        s = flow.apply(current, action, now=now, **args)
    return _save(row, key, actor, request, s)


def desk_urls(*, authorize, identity, clock):
    """Mount with include(). Authenticate in middleware. All mutations use server time."""
    from django import forms
    from django.http import JsonResponse
    from django.urls import path
    from django.views.decorators.csrf import csrf_protect
    from django.views.decorators.http import require_GET, require_POST

    from .graph import Conflict

    class Vote(forms.Form):
        key = forms.CharField(max_length=120)
        expected = forms.IntegerField(min_value=1)
        seat = forms.CharField(max_length=80)
        path = forms.CharField(max_length=1024)

    @require_GET
    def listing(request, seat):
        actor = identity(request)
        if not actor:
            return JsonResponse({}, status=403)
        rows = []
        now = int(clock())
        for task in (
            Assignment.objects.filter(seat=seat)
            .select_related("instance")
            .order_by("due", "instance_id", "path")
            .iterator()
        ):
            row = task.instance
            t = row.state["active"][task.path]
            if (
                t.get("owners", {}).get(seat, actor) != actor
                or actor in t["votes"].values()
                or t.get("due", now + 1) <= now
            ):
                continue
            if authorize(
                actor,
                row,
                {
                    "action": "vote",
                    "args": {"path": task.path, "seat": seat, "actor": actor},
                    "now": now,
                    "expected": row.revision,
                    "target": None,
                },
            ):
                rows.append(
                    {
                        "run": row.pk,
                        "path": task.path,
                        "expected": row.revision,
                        "due": task.due,
                    }
                )
                if len(rows) >= 100:
                    break
        return JsonResponse({"tasks": rows})

    @require_POST
    @csrf_protect
    @transaction.atomic
    def vote(request, run):
        actor = identity(request)
        if not actor:
            return JsonResponse({}, status=403)
        form = Vote(request.POST)
        if not form.is_valid():
            return JsonResponse({"errors": form.errors}, status=400)
        try:
            Instance.objects.select_for_update().only("pk").get(pk=run)
            now = int(clock())
            prior = Entry.objects.filter(
                instance_id=run, key=form.cleaned_data["key"], actor=actor
            ).first()

            def check(who, row, cmd):
                return authorize(who, row, cmd | {"now": now})

            state = send(
                run,
                "vote",
                actor=actor,
                authorize=check,
                now=prior.request["now"] if prior else now,
                **form.cleaned_data,
            )
        except (PermissionError, Instance.DoesNotExist):
            return JsonResponse({}, status=403)
        except Conflict:
            return JsonResponse({}, status=409)
        return JsonResponse({"revision": state.revision, "status": state.status})

    return [
        path("inbox/<str:seat>/", listing, name="flowroom-inbox"),
        path("vote/<str:run>/", vote, name="flowroom-vote"),
    ]


class DjangoWorkflow:
    """Small model-bound approval recipe. Persist the object's stable reference."""

    model: type[models.Model]
    seats: tuple[str, ...]
    version = 1

    @classmethod
    def build(cls):
        from .graph import Flow, end, task
        from .stages import everyone

        return Flow(
            cls.model._meta.label_lower.replace(".", "_") + "_" + cls.__name__,
            cls.version,
            "review",
            review=task(everyone(*cls.seats), "done"),
            done=end(),
        )

    @classmethod
    def start(cls, obj: models.Model, *, actor, now):
        require(
            isinstance(obj, cls.model) and obj.pk is not None and not obj._state.adding,
            "Supply a saved model",
        )
        flow = cls.build()
        return start(f"{flow.name}:{obj.pk}", flow, actor=actor, now=now, object_pk=str(obj.pk))
