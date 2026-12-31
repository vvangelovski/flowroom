"""Post-signoff only, via python cluster.py pg_boundaries."""

import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from flowroom import Flow, PostgresStore, effect, end
from tests import test_boundaries


class PostgresBoundaries(test_boundaries.Boundaries):
    def setUp(self):
        self.connect = lambda: PostgresStore("")

    def test_two_claimants(self):
        with self.connect() as db:
            db.start("race", Flow("race", 1, "a", a=effect("book", "done"), done=end()))
        gate = Barrier(2)

        def claim():
            with self.connect() as db:
                gate.wait(timeout=10)
                return db.claim(0)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(claim) for _ in range(2)]
            winners = [job for future in futures if (job := future.result())]
        self.assertEqual(len(winners), 1)
        with self.connect() as db:
            db.settle(winners[0], success=True, now=1)
            self.assertEqual(db.replay("race").status, "completed")


if __name__ == "__main__":
    assert (
        __debug__
        and os.environ["FLOW_LAB"]
        and os.environ["PGHOST"] == "127.0.0.1"
        and os.environ["PGUSER"] == "lab"
    )
    with PostgresStore("", install=True):
        pass
    unittest.main(verbosity=2)
