"""Urban Company: the careers SPA loads every opening from one JSON endpoint."""
from __future__ import annotations

from ...http import parse_json, request, require
from ...models import Job


async def fetch(client, target) -> list[Job]:
    resp = await request(client, "POST", target.params["api"], headers={"Accept": "application/json"})
    data = parse_json(resp)
    require(isinstance(data, dict) and isinstance(data.get("jobs"), list), "urban company jobs[]")
    out = []
    for j in data["jobs"]:
        jid = j.get("job_id")
        if not jid:
            continue
        locs = [l for l in (j.get("location") or j.get("location_city") or []) if l]
        out.append(Job(company=target.company, job_id=str(jid), title=j.get("job_title") or "",
                       location="; ".join(locs), posted="",
                       url=f"https://careers.urbancompany.com/jobDetail?id={jid}"))
    return out
