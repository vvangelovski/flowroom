"""Run every exchange challenge without a peer file."""

import json
from pathlib import Path
from unittest import TestCase

from .cross import replay


class Cross(TestCase):
    def test_portable(self) -> None:
        stripped = json.loads(replay(Path(__file__).with_name("export.json")))
        self.assertEqual(len(stripped), 10)
        for row in stripped:
            self.assertEqual(set(row), {"case", "receipt", "history", "tip", "artifact"})
