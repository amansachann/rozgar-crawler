"""Greenhouse: GET https://boards-api.greenhouse.io/v1/boards/{token}/jobs"""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job


def _location(j: dict) -> str:
    """location.name, plus any custom "...Location" field: some boards (Cloudflare) put only
    "Hybrid" in location.name and the city in a custom field."""
    parts = [(j.get("location") or {}).get("name") or ""]
    for m in j.get("metadata") or []:
        if "location" in (m.get("name") or "").lower() and m.get("value"):
            v = m["value"]
            parts += [str(x) for x in v] if isinstance(v, list) else [str(v)]
    return "; ".join(dict.fromkeys(p for p in parts if p))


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
            location=_location(j),
            posted=j.get("first_published") or j.get("updated_at") or "",
            url=url,
        ))
    return out
