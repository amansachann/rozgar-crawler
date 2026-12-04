"""Ashby: GET https://api.ashbyhq.com/posting-api/job-board/{org}"""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, f"https://api.ashbyhq.com/posting-api/job-board/{target.params['org']}")
    require(isinstance(data, dict) and isinstance(data.get("jobs"), list), "ashby jobs[]")
    out = []
    for j in data["jobs"]:
        if j.get("isListed") is False:
            continue
        parts = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
        loc = "; ".join(dict.fromkeys(p for p in parts if p))
        country = (((j.get("address") or {}).get("postalAddress") or {}).get("addressCountry") or "")
        if country and country.lower() not in loc.lower():
            loc = f"{loc}, {country}" if loc else country
        if j.get("isRemote") or (j.get("workplaceType") or "").lower() == "remote":
            loc = f"{loc} (Remote)"
        url = j.get("jobUrl") or ""
        out.append(Job(company=target.company, job_id=str(j.get("id") or url), title=j.get("title") or "",
                       location=loc, posted=(j.get("publishedAt") or "")[:10], url=url))
    return out
