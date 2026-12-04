import json
from pathlib import Path

import pytest

from jobpilot.config import Target, load_filters
from jobpilot.filters import Filters

FIX = Path(__file__).parent / "fixtures"


def fixture(name: str):
    return json.loads((FIX / name).read_text())


@pytest.fixture
def filters() -> Filters:
    return Filters(load_filters())


def target(company, kind, **params) -> Target:
    return Target(company=company, kind=kind, params=params)
