"""Amazon: amazon.jobs search.json (URL in targets.yaml)."""
from __future__ import annotations

from ...http import get_json, require
from ...models import Job


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, target.params["url"])
    require(isinstance(data, dict) and isinstance(data.get("jobs"), list), "amazon jobs[]")
    out = []
    for j in data["jobs"]:
        url = "https://www.amazon.jobs" + (j.get("job_path") or "")
        out.append(Job(company=target.company, job_id=str(j.get("id_icims") or j.get("id") or url),
                       title=j.get("title") or "", location=j.get("normalized_location") or j.get("location") or "",
                       posted=j.get("posted_date") or "", url=url))
    return out
