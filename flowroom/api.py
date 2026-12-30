"""Application definitions with no ORM dependency."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Protocol

type Signoffs = tuple[str, ...]


def all_of(*roles: str) -> Signoffs:
    return roles


class Routed[R: StrEnum](Protocol):
    @property
    def route(self) -> R: ...
    def explain(self) -> str: ...


class Router[F, R: StrEnum](Protocol):
    @property
    def routes(self) -> type[R]: ...
    def decide(self, facts: F) -> Routed[R]: ...


@dataclass(frozen=True, slots=True)
class Plan[R: StrEnum]:
    decision: Routed[R]
    required: Signoffs

    def explain(self) -> str:
        return f"{self.decision.explain()}. Required approvals: {', '.join(self.required)}."


class Workflow[F, R: StrEnum]:
    policy: Router[F, R]
    approvals: Mapping[R, Signoffs]
    version: int

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        routes = cls.policy.routes
        issues = []
        if type(cls.version) is not int or cls.version < 1:
            issues.append(ValueError("Expected a positive workflow version"))
        for route in routes:
            if route not in cls.approvals:
                issues.append(ValueError(f"Missing approvals for {route.name}"))
        for route, roles in cls.approvals.items():
            if type(route) is not routes:
                issues.append(ValueError(f"Unknown route {route!r}"))
            if (
                not isinstance(roles, tuple)
                or not roles
                or not all(isinstance(s, str) and s.strip() for s in roles)
                or len(set(roles)) != len(roles)
            ):
                issues.append(ValueError(f"Use distinct, nonempty roles for {route}"))
        if issues:
            raise ExceptionGroup(cls.__name__, issues)
        cls.approvals = MappingProxyType(dict(cls.approvals))

    @classmethod
    def plan(cls, facts: F) -> Plan[R]:
        decision = cls.policy.decide(facts)
        if type(decision.route) is not cls.policy.routes:
            raise TypeError("Router returned an unexpected route")
        return Plan(decision, cls.approvals[decision.route])

    @classmethod
    def required(cls, facts: F) -> Signoffs:
        return cls.plan(facts).required

    @classmethod
    def snapshot(cls) -> dict:
        return {
            "version": cls.version,
            "rules": {k.value: list(v) for k, v in cls.approvals.items()},
        }


@dataclass(frozen=True, slots=True)
class Impact:
    before: Signoffs
    after: Signoffs
    reset: tuple[tuple[str, str], ...]

    @property
    def added(self) -> Signoffs:
        return tuple(x for x in self.after if x not in self.before)

    @property
    def removed(self) -> Signoffs:
        return tuple(x for x in self.before if x not in self.after)

    def explain(self) -> str:
        return f"Add {', '.join(self.added) or 'none'}. Remove {', '.join(self.removed) or 'none'}. Reset {', '.join(f'{role} ({name})' for role, name in self.reset) or 'none'}."


def compare[F, R: StrEnum](
    old: type[Workflow[F, R]],
    new: type[Workflow[F, R]],
    facts: F,
    *,
    votes: Mapping[str, str] | None = None,
) -> Impact:
    before = old.required(facts)
    after = new.required(facts)
    if old.policy.routes is not new.policy.routes:
        raise TypeError("Use workflows with compatible routes")
    if new.version <= old.version:
        raise ValueError("Target a newer workflow version")
    if votes and (not set(votes) < set(before) or len(set(votes.values())) != len(votes)):
        raise ValueError("Expected distinct votes on a pending source review")
    return Impact(before, after, tuple((votes or {}).items()))
