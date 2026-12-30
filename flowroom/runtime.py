"""Django entry point. Import after configuring Django."""

from dataclasses import dataclass
from typing import Literal

from .api import Impact
from .engine import Conflict, perform
from .models import Review
from .planner import preview

type Action = Literal["approve", "reset", "migrate", "return"]


@dataclass(frozen=True, slots=True, kw_only=True)
class Command:
    review: int
    revision: int
    generation: int
    actor: str
    key: str
    action: Action
    data: dict

    @classmethod
    def for_review(cls, r: Review, *, actor: str, key: str, action: Action, **data):
        return cls(
            review=r.pk,
            revision=r.revision,
            generation=r.generation,
            actor=actor,
            key=key,
            action=action,
            data=data,
        )


@dataclass(frozen=True, slots=True)
class Migration:
    impact: Impact
    command: Command


@dataclass(frozen=True, slots=True)
class Runtime:
    definitions: object
    resolve: object

    def preview(
        self, r: Review, *, workflow: int, policy: int, actor: str, key: str
    ) -> Migration:
        if type(workflow) is not int or type(policy) is not int:
            raise ValueError("Use integer version numbers")
        plan = preview(r, self.definitions, workflow, policy)
        return Migration(
            Impact(tuple(plan["old"]), tuple(plan["new"]), tuple(r.votes.items())),
            Command.for_review(r, actor=actor, key=key, action="migrate", plan=plan),
        )

    def execute(self, c: Command):
        if not isinstance(c, Command):
            raise TypeError("Use a Command or the command from a migration preview")
        if c.action == "migrate":
            try:
                w = c.data["plan"]["definition"]["version"]
                p = c.data["plan"]["decision"]["table"]["version"]
                if type(w) is not int or type(p) is not int:
                    raise TypeError
            except (KeyError, TypeError) as e:
                raise Conflict(
                    "invalid_plan", "Submit the command returned by preview()."
                ) from e
        try:
            return perform(
                (c.review, c.revision, c.generation, c.actor, c.action, c.key, c.data),
                self.definitions,
                self.resolve,
            )
        except Conflict:
            raise
        except ValueError as e:
            raise Conflict(
                "domain_rejected",
                str(e) or "Check subject status, actor permissions and action fields.",
            ) from e
