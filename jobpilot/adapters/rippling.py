"""Rippling ATS public board: GET https://api.rippling.com/platform/api/ats/v1/board/{slug}/jobs

A job open in several places is returned once per location, with the same uuid.
"""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job


def parse(company: str, data) -> list[Job]:
    require(isinstance(data, list), "rippling job list")
    jobs: dict[str, Job] = {}
    for j in data:
        jid = str(j.get("uuid") or "")
        if not jid:
            continue
        loc = (j.get("workLocation") or {}).get("label") or ""
        if jid in jobs:
            if loc and loc not in jobs[jid].location:
                jobs[jid].location = "; ".join(x for x in (jobs[jid].location, loc) if x)
            continue
        jobs[jid] = Job(company=company, job_id=jid, title=j.get("name") or "", location=loc,
                        url=j.get("url") or "")
    return list(jobs.values())


async def fetch(client, target) -> list[Job]:
    return parse(target.company, await get_json(client, target.params["api"]))
