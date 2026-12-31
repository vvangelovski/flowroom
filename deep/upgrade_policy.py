from flowroom import Flow, Store, end, everyone, task
from flowroom.access import Desk

from .check import compare, mutant, record
from .spec import after_upgrade


def make(version, path):
    return Flow(
        "order",
        version,
        path,
        **{path: task(everyone("finance", "director"), "done"), "done": end()},
    )


def run(keep, backend):
    from flowroom.django import send, start
    from flowroom.graph import Snapshot, dump
    from flowroom.models import Entry, Instance

    run_id = "keep" if keep else "reset"
    old, new = make(1, "review"), make(2, "panel")
    plan = old.upgrade_to(new).rename("review", "panel")
    plan = plan.preserve_votes("finance") if keep else plan.reset_votes("finance")
    members = {"A", "B", "admin"}

    def allowed(actor, *args):
        return actor in members

    with Store() as db:
        if backend == "desk":
            db.start(run_id, old)
            act = Desk(db, allowed).act
        else:
            start(run_id, old, actor="admin", now=0)

            def act(*args, **kwargs):
                return send(*args, authorize=allowed, **kwargs)

        act(
            run_id, "vote", key="a", path="review", seat="finance", actor="A", expected=1, now=1
        )
        if backend == "desk":
            plan.apply(db, run_id, key="m", expected=2, now=2, reason="rename")
        else:
            send(
                run_id,
                "upgrade",
                key="m",
                actor="admin",
                authorize=allowed,
                target=new,
                policy=plan.policy(),
                reason="rename",
                now=2,
                expected=2,
            )
        members.remove("A")
        try:
            act(
                run_id,
                "vote",
                key="b",
                path="panel",
                seat="director",
                actor="B",
                expected=3,
                now=3,
            )
            status = "ok"
        except PermissionError:
            status = "PermissionError"
        if backend == "desk":
            state = db.replay(run_id)
        else:
            state = Snapshot(dump(Instance.objects.get(pk=run_id).state))
            compare(Entry.objects.filter(instance_id=run_id).count(), state.revision)
        actual = (status, state.revision, state.data["active"]["panel"]["votes"])
        compare(actual, after_upgrade(keep))
        mutant(actual, after_upgrade(not keep))
        return actual


def main():
    from django_demo import call_command

    call_command("migrate", verbosity=0)
    record("revoked", [(k, b, run(k, b)) for k in (False, True) for b in ("desk", "django")])


if __name__ == "__main__":
    main()
