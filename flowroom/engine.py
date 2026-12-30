"""Reusable review commands. The application supplies rules and a subject adapter."""

from django.db import transaction

from .models import Actor, Change, Review
from .planner import branches, preview


class Conflict(ValueError):
    def __init__(self, code: str, detail: str):
        self.code = code
        super().__init__(detail)


@transaction.atomic
def perform(cmd, app, resolve):
    pk, rev, gen, name, action, key, data = cmd
    r = Review.objects.select_for_update().get(pk=pk)
    locked = {
        a.name: a
        for a in Actor.objects.select_for_update()
        .filter(name__in={name, *r.votes.values()})
        .order_by("pk")
    }
    actor = locked.get(name)
    if not actor or not actor.active or not key or len(key) > 80:
        raise Conflict(
            "invalid_request",
            "Use an active actor and a command key of 1–80 characters.",
        )
    payload = {"revision": rev, "generation": gen, "name": name, "op": action, "data": data}
    old = r.change_set.filter(command=key).first()
    if old:
        if old.payload != payload:
            raise Conflict(
                "key_reused", "Retry the original payload or choose a new command key."
            )
        return old
    if r.state != "pending" or gen != r.generation:
        raise Conflict("round_changed", "Refresh the review before submitting a new command.")
    if rev != r.revision and (
        action != "approve"
        or rev > r.revision
        or not r.change_set.filter(number=rev, snapshot__generation=gen).exists()
    ):
        raise Conflict(
            "stale_revision", "Reload the current revision and preview changes again."
        )
    adapter = resolve(r.domain)
    obj = adapter.lock(r)
    required = branches(r, app)
    if action in ("reset", "migrate"):
        if actor.role != "operator":
            raise Conflict(
                "operator_required", "Only an operator can migrate or reset a review."
            )
        if action == "migrate":
            plan = data["plan"]
            w, p = plan["definition"]["version"], plan["decision"]["table"]["version"]
            if plan != preview(r, app, w, p):
                raise Conflict(
                    "plan_changed", "Generate a new preview from the current review."
                )
            r.definition, r.policy, r.decision = plan["definition"], p, plan["decision"]
        elif not r.votes:
            raise Conflict("no_votes", "This review has no votes to reset.")
        r.votes = {}
    elif action == "approve":
        if actor.role not in required or actor.role in r.votes or name in r.votes.values():
            raise Conflict(
                "ineligible", "Choose a required role that has not voted in this round."
            )
        adapter.authorize(obj, actor)
        r.votes[actor.role] = name
        if set(required) == set(r.votes):
            for seat, voter in r.votes.items():
                if not locked[voter].active or locked[voter].role != seat:
                    raise Conflict(
                        "reviewer_changed",
                        "Reset prior votes and obtain fresh approvals.",
                    )
                adapter.authorize(obj, locked[voter])
            adapter.finish(obj, r.votes)
            r.state = "closed"
    elif action == "return":
        r.state = adapter.send_back(obj, actor, data)
        r.votes = {}
        r.decision = {}
    else:
        raise Conflict("unknown_action", "Use approve, return, reset or migrate.")
    if action != "approve" or r.state == "closed":
        r.generation += 1
    r.subject_revision = obj.revision
    r.revision += 1
    r.save()
    return Change.objects.create(
        review=r,
        number=r.revision,
        actor=name,
        action=action,
        command=key,
        payload=payload,
        snapshot={
            k: getattr(r, k)
            for k in (
                "state",
                "decision",
                "votes",
                "definition",
                "policy",
                "revision",
                "generation",
                "subject_revision",
            )
        },
    )
