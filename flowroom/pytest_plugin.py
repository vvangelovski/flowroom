"""Enable explicitly with pytest -p flowroom.pytest_plugin."""

import pytest

from .store import Store
from .testing import Scenario


@pytest.fixture
def flow_store(tmp_path):
    with Store(tmp_path / "cases.sqlite3") as store:
        yield store


@pytest.fixture
def scenario():
    return Scenario
