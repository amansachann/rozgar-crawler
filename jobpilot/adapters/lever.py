"""Lever: GET https://api.lever.co/v0/postings/{slug}?mode=json"""
from __future__ import annotations

from datetime import datetime, timezone

from ..http import get_json, require
from ..models import Job


def _date(ms) -> str:
    try:
        return datetime.fromtimestamp(int(ms) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, f"https://api.lever.co/v0/postings/{target.params['slug']}?mode=json")
    require(isinstance(data, list), "lever postings list")
    out = []
    for j in data:
        cats = j.get("categories") or {}
        locs = [cats.get("location") or ""] + list(cats.get("allLocations") or [])
        locs = list(dict.fromkeys(l for l in locs if l))
        loc = "; ".join(locs)
        if (j.get("workplaceType") or "").lower() == "remote":
            loc = f"{loc} (Remote)" if loc else "Remote"
        url = j.get("hostedUrl") or ""
        out.append(Job(company=target.company, job_id=str(j.get("id") or url), title=j.get("text") or "",
                       location=loc, posted=_date(j.get("createdAt")), url=url))
    return out
