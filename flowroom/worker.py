"""Handlers run outside the database transaction. Deduplicate by (run, token)."""

from time import sleep, time

from .store import Store


def work_once(store: Store, handlers, *, clock=time, lease=60):
    now = int(clock())
    expired = store.sweep(now)
    job = store.claim(now, seconds=lease)
    if job is None:
        return bool(expired)
    try:
        handlers[job["name"]](job["run"], job["token"])
    except Exception:
        store.settle(job, now=int(clock()), success=False)
        raise
    store.settle(job, now=int(clock()), success=True)
    return True


def serve(store, handlers, *, stop, idle=1, clock=time, lease=60, on_error):
    while not stop():
        try:
            if work_once(store, handlers, clock=clock, lease=lease):
                continue
        except Exception as exc:
            on_error(exc)
        sleep(idle)
