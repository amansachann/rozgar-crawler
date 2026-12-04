"""Adapter registry: picks the fetch function for a Target."""
from __future__ import annotations

from functools import partial
from typing import Awaitable, Callable

from ..config import Target
from ..models import Job
from . import ashby, eightfold, greenhouse, lever, oracle, smartrecruiters, workday
from .custom import amazon, atlassian, jpmc, microsoft
from .html import apple, avature, deshaw, goldman, google, phb, talentbrew, urban_company

Fetcher = Callable[..., Awaitable[list[Job]]]

BY_KIND: dict[str, Fetcher] = {
    "workday": workday.fetch,
    "greenhouse": greenhouse.fetch,
    "lever": lever.fetch,
    "ashby": ashby.fetch,
    "smartrecruiters": smartrecruiters.fetch,
}


async def _uber(client, target):
    return await oracle.fetch(client, target.company, target.params["api"],
                              "https://iaziqy.fa.ocs.oraclecloud.com/hcmUI/CandidateExperience/en/sites/UberCareers/job/{id}")


async def _qualcomm(client, target):
    return await eightfold.fetch(client, target.company, target.params["url"], pages=2)


async def _morgan_stanley(client, target):
    return await eightfold.fetch(client, target.company, target.params["api"], pages=2)


# custom_json and html targets have one adapter per company, keyed by company name.
BY_COMPANY: dict[str, Fetcher] = {
    # custom_json
    "Amazon": amazon.fetch,
    "JPMorgan Chase": jpmc.fetch,
    "Atlassian": atlassian.fetch,
    "Microsoft": microsoft.fetch,
    "Qualcomm": _qualcomm,
    # html (see targets.yaml `api:` for the endpoint each one really calls)
    "Apple": apple.fetch,
    "Google": google.fetch,
    "Nutanix": phb.fetch,
    "ServiceNow": phb.fetch,
    "Optum (UnitedHealth Group)": talentbrew.fetch,
    "MetLife": partial(avature.fetch, offset_param="jobOffset"),
    "Siemens": partial(avature.fetch, offset_param="folderOffset"),
    "Urban Company": urban_company.fetch,
    "Uber": _uber,
    "Intuit": talentbrew.fetch,
    "Lowe's India": workday.fetch,
    "Morgan Stanley": _morgan_stanley,
    "Disney": talentbrew.fetch,
    "Goldman Sachs": goldman.fetch,
    "D.E. Shaw": deshaw.fetch,
    "DBS": workday.fetch,
}


def get_adapter(target: Target) -> Fetcher | None:
    if target.kind in BY_KIND:
        return BY_KIND[target.kind]
    return BY_COMPANY.get(target.company)
