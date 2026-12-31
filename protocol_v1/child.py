"""One disposable participant. Never launched by production code."""

import os
import signal
import sys
from pathlib import Path

from flowroom import Conflict

from .export import A, B, G, finish, host
from .model import Hold


def run(root: Path, cmd: str) -> str:
    h = host(root)
    if cmd in ("beta", "gamma"):
        try:
            h.admit(B if cmd == "beta" else G)
        except Hold:
            return "lost"
        return "won"
    if cmd == "repair":
        try:
            finish(h, A, 6)
        except (Conflict, Hold):
            return "blocked"
        return h.verdict(A)

    def cut(point: str) -> None:
        if point == cmd:
            os._exit(73)

    h.hook = cut
    h.admit(A)
    cut("admit")
    w = h.claim(A, 1)
    cut("claim")
    for step in ("pinned", "logged", "done"):
        assert h.advance(w, 1) == step
        cut(step)
    raise RuntimeError("unreached cut")


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, lambda *_: os._exit(98))
    signal.alarm(6)
    _, path, action = sys.argv
    if action.startswith("+"):
        print("ready", flush=True)
        assert input() == "go"
    print(run(Path(path), action.removeprefix("+")))
