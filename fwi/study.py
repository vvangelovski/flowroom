import signal
from types import FrameType

from .checks import peers, visibility
from .cuts import crashes, workers
from .faults import reconcile, retries, rollback, window
from .samples import scenarios


def deadline(number: int, frame: FrameType | None) -> None:
    raise TimeoutError("FWI run exceeded safety bound")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    signal.signal(signal.SIGALRM, deadline)
    signal.alarm(45)
    peers()
    visibility()
    crashes()
    workers()
    retries()
    reconcile()
    rollback()
    window()
    scenarios()
