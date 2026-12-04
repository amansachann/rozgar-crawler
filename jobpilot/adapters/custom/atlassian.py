"""Atlassian: one big JSON list of every open role worldwide; the location filter keeps India."""
from __future__ import annotations

from ...http import get_json, require
from ...models import Job


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, target.params["url"])
    require(isinstance(data, list), "atlassian listings list")
    out = []
    for j in data:
        jid = j.get("id")
        if not jid:
            continue
        out.append(Job(company=target.company, job_id=str(jid), title=j.get("title") or "",
                       location="; ".join(j.get("locations") or []),
                       posted=((j.get("portalJobPost") or {}).get("updatedDate") or "")[:10],
                       url=f"https://www.atlassian.com/company/careers/details/{jid}"))
    return out
