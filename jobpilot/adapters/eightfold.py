"""Eightfold career sites (/api/pcsx/search): used by Microsoft and Morgan Stanley."""
from __future__ import annotations

from datetime import datetime, timezone
from urllib.parse import urlsplit

from ..http import get_json, require
from ..models import Job


def _posted(ts) -> str:
    try:
        ts = int(ts)
        if ts > 10**12:
            ts //= 1000
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError):
        return ""


def parse(company: str, data, origin: str) -> list[Job]:
    payload = data.get("data", data) if isinstance(data, dict) else None
    positions = payload.get("positions") if isinstance(payload, dict) else None
    require(isinstance(positions, list), "eightfold data.positions[]")
    out = []
    for p in positions:
        jid = p.get("id") or p.get("displayJobId")
        if not jid:
            continue
        locs = p.get("locations") or p.get("standardizedLocations") or p.get("location") or []
        path = p.get("positionUrl") or p.get("canonicalPositionUrl") or f"/careers/job/{jid}"
        url = path if path.startswith("http") else origin + path
        out.append(Job(company=company, job_id=str(jid), title=p.get("name") or p.get("title") or "",
                       location="; ".join(locs) if isinstance(locs, list) else str(locs),
                       posted=_posted(p.get("postedTs") or p.get("t_create")), url=url))
    return out


async def fetch(client, company: str, url: str, pages: int = 1, page_size: int = 10) -> list[Job]:
    """`url` is a full pcsx/search URL with start=0; extra pages use start=10, 20, ..."""
    parts = urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}"
    jobs: dict[str, Job] = {}
    for page in range(pages):
        page_url = url.replace("start=0", f"start={page * page_size}") if page else url
        batch = parse(company, await get_json(client, page_url), origin)
        for j in batch:
            jobs.setdefault(j.job_id, j)
        if len(batch) < page_size:
            break
    return list(jobs.values())
