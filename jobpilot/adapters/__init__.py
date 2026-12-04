"""Adapter registry: picks the fetch function for a Target."""
from __future__ import annotations

from typing import Awaitable, Callable

from ..config import Target
from ..models import Job
from . import ashby, greenhouse, lever, smartrecruiters, workday
from .custom import amazon, atlassian, jpmc, microsoft

Fetcher = Callable[..., Awaitable[list[Job]]]

BY_KIND: dict[str, Fetcher] = {
    "workday": workday.fetch,
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "smartrecruiters": smartrecruiters.fetch,
}

# custom_json and html targets have one adapter per company, keyed by company name.
BY_COMPANY: dict[str, Fetcher] = {
    "Amazon": amazon.fetch,
    "JPMorgan Chase": jpmc.fetch,
    "Atlassian": atlassian.fetch,
    "Microsoft": microsoft.fetch,
}


def get_adapter(target: Target) -> Fetcher | None:
    if target.kind in BY_KIND:
        return BY_KIND[target.kind]
    return BY_COMPANY.get(target.company)
