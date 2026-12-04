"""Greenhouse: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs"""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, f"https://boards-api.greenhouse.io/v1/boards/{target.params['token']}/jobs")
    require(isinstance(data, dict) and isinstance(data.get("jobs"), list), "greenhouse jobs[]")
    out = []
    for j in data["jobs"]:
        url = j.get("absolute_url") or ""
        out.append(Job(
            company=target.company,
            job_id=str(j.get("id") or url),
            title=j.get("title") or "",
            location=(j.get("location") or {}).get("name") or "",
            posted=j.get("first_published") or j.get("updated_at") or "",
            url=url,
        ))
    return out
