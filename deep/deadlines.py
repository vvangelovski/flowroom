from flowroom import Flow, deadlines_are_reachable, end, eventually_completes, first, task
from flowroom.samples import example

from .check import compare, mutant, record
from .spec import deadline_trace


def main():
    rows = []
    for domain in ("maintenance", "procurement"):
        f = example(domain)
        for high in (False, True):
            s = f.start(high=high)
            trace = [(s.pending[0], s.due)]
            if high:
                for now in (86400, 172800):
                    s = f.apply(s, "tick", now=now)
                    trace.append((s.pending[0], s.due))
                    s = f.apply(
                        s, "vote", now=now, path="escalate", seat="supervisor", actor="lead"
                    )
                    trace.append((s.pending[0], s.due))
            compare(trace, deadline_trace(high))
            mutant(trace, [(trace[0][0], 5), *trace[1:]])
            for bound in (1, 32):
                r = f.verify(
                    [deadlines_are_reachable(), eventually_completes()],
                    cases=[{"high": high}],
                    limit=bound,
                    depth=8,
                )
                deadline, progress = r.results
                compare(progress.status, "inconclusive")
                compare(deadline.status, "inconclusive" if high and bound == 1 else "violated")
                if deadline.scenario is not None:
                    witness = deadline.scenario
                    compare(witness["facts"], {"high": high})
                    compare(
                        witness["steps"], [{"action": "tick", "now": 86400}] if high else []
                    )
                    state = f.start(**witness["facts"])
                    for step in witness["steps"]:
                        state = f.apply(state, **step)
                    compare(state.due, None)
                elif deadline.status == "violated":
                    raise AssertionError("missing witness")
                rows.append(
                    (
                        domain,
                        high,
                        trace,
                        bound,
                        r.states,
                        r.truncated,
                        deadline.status,
                        progress.status,
                    )
                )
    for timed in (False, True):
        args = {"timeout": 2, "expired": "done"} if timed else {}
        f = Flow("control", 1, "task", task=task(first("user"), "done", **args), done=end())
        verdict = f.verify([deadlines_are_reachable()], limit=8, depth=4).results[0]
        compare(verdict.status, "proven" if timed else "violated")
    print(rows)
    record("deadline", rows)


if __name__ == "__main__":
    main()
