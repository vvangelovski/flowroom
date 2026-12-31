"""Only disposable subprocesses enter here."""

import os
import signal
import sys
from pathlib import Path

import ledgerroom as lr
import storeroom.core as sr

from flowroom import Store

from .checks import scan
from .host import Lab


def act(lab: Lab, op: str, t: int) -> str:
    if op == "check":
        return scan(lab)
    if op == "claim":
        with Store(lab.flow) as db:
            return "claim" if db.claim(t, seconds=2) else "none"
    if op in ("beta", "gamma"):
        try:
            lab.publish("r2" if op == "beta" else "r3", op.encode(), 1)
            return "won"
        except sr.Conflict:
            return "stale"
    if op in ("r2", "r3"):
        try:
            lab.log.append(lr.Event("east", "case-7", 2, op, "test", "{}"))
            return "won"
        except lr.Conflict:
            return "stale"
    return lab.repair(t, op)


if __name__ == "__main__":
    signal.signal(signal.SIGALRM, lambda *_: os._exit(98))
    signal.alarm(6)
    _, path, cmd, second = sys.argv
    if cmd.startswith("+"):
        print("ready", flush=True)
        assert input() == "go"
    print(act(Lab(Path(path)), cmd.removeprefix("+"), int(second)))
