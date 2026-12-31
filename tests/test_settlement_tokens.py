from unittest import TestCase

from flowroom import Conflict, Flow, Store, effect, end


class SettlementTokens(TestCase):
    def test_fresh_and_duplicate(self):
        for success in (True, False):
            with Store() as db:
                db.start("x", Flow("send", 1, "a", a=effect("send", "done"), done=end()))
                job = db.claim(0)
                self.assertEqual(job["token"], 1)
                for duplicate in (False, True):
                    before = db.history("x")
                    for token in (True, 1.0, 2):
                        with (
                            self.subTest(success=success, duplicate=duplicate, token=token),
                            self.assertRaises(Conflict),
                        ):
                            db.settle(job | {"token": token}, now=1, success=success)
                    self.assertEqual(db.history("x"), before)
                    settled = db.settle(job, now=1, success=success)
                    self.assertEqual(settled.revision, 3)
                    self.assertEqual(db.replay("x"), settled)
