"""Run python -S -m review150.apps from the checkout with assertions enabled."""

from flowroom import Conflict, Flow, Store, end, everyone, first, quorum, task

# Each fixture lists the rule and a successful sequence of seats.
APPS = {
    "maintenance": (first("safety", "quality"), ("quality",)),
    "procurement": (quorum(2, "finance", "director", "audit"), ("finance", "audit")),
    "leave": (first("manager"), ("manager",)),
    "invoice": (everyone("accounts", "controller"), ("controller", "accounts")),
    "onboarding": (everyone("hr", "it"), ("hr", "it")),
    "incident": (first("primary", "backup"), ("backup",)),
    "change": (quorum(2, "ops", "security", "owner"), ("security", "owner")),
    "returns": (first("warehouse"), ("warehouse",)),
    "expense": (everyone("manager", "finance"), ("manager", "finance")),
    "document": (everyone("editor", "legal"), ("legal", "editor")),
}


def approve(name, rule, seats):
    flow = Flow(name, 1, "review", review=task(rule, "done"), done=end())
    with Store() as db:
        state = db.start(name, flow)
        for i, seat in enumerate(seats, 1):
            assert state.pending == ("review",)
            state = db.send(
                name, "vote", actor=seat, seat=seat, path="review", key=seat, expected=i, now=i
            )
        assert state.status == "completed" and db.replay(name) == state
        print(name, state.revision, state.status)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    for name, (rule, seats) in APPS.items():
        approve(name, rule, seats)
    try:
        Flow("invalid", 1, "review", review=task(first("lead"), "missing"))
    except Conflict as exc:
        assert "Unknown target at review" in str(exc)
    else:
        raise AssertionError("Missing target accepted")
