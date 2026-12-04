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


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """Tests run without the real pacing gaps and 429 back-off sleeps."""
    from jobpilot import http
    monkeypatch.setattr(http, "PACED_DOMAINS", {d: 0.0 for d in http.PACED_DOMAINS})
    monkeypatch.setattr(http, "RETRY_429_DEFAULT", 0.0)
    monkeypatch.setattr(http, "_next_slot", {})
