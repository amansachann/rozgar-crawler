"""Microsoft: apply.careers.microsoft.com /api/pcsx/search (Eightfold).

Behind bot protection: from many networks it answers 429 / a block page. That is
reported through health; the response shape below follows Eightfold's pcsx API
and could not be checked live from the development machine.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ...http import get_json, require
from ...models import Job


def _posted(ts) -> str:
    try:
        ts = int(ts)
        if ts > 10**12:
            ts //= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, target.params["url"])
    payload = data.get("data", data) if isinstance(data, dict) else None
    positions = payload.get("positions") if isinstance(payload, dict) else None
    require(isinstance(positions, list), "microsoft data.positions[]")
    out = []
    for p in positions:
        jid = p.get("id") or p.get("displayJobId")
        if not jid:
            continue
        locs = p.get("locations") or p.get("standardizedLocations") or []
        path = p.get("positionUrl") or f"/careers/job/{jid}"
        url = path if path.startswith("http") else f"https://apply.careers.microsoft.com{path}"
        out.append(Job(company=target.company, job_id=str(jid), title=p.get("name") or p.get("title") or "",
                       location="; ".join(locs) if isinstance(locs, list) else str(locs),
                       posted=_posted(p.get("postedTs")), url=url))
    return out
