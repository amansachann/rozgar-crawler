"""Phenom career sites (Franklin Templeton): the results page embeds its jobs as JSON."""
from __future__ import annotations

import json
from urllib.parse import urlsplit

from ...http import FetchError, get_text
from ...models import Job
from ._common import no_list


def parse(company: str, html: str, origin: str) -> list[Job]:
    start = html.find('"eagerLoadRefineSearch"')
    at = html.find('"jobs":[', max(start, 0))
    if at < 0:
        raise no_list(html, "phenom jobs[] missing")
    try:
        rows, _ = json.JSONDecoder().raw_decode(html[at + len('"jobs":'):])
    except ValueError as exc:
        raise FetchError(f"phenom jobs[] is not JSON: {exc}")
    out = []
    for r in rows:
        jid = str(r.get("jobId") or r.get("reqId") or r.get("jobSeqNo") or "")
        locs = r.get("multi_location") or []
        loc = "; ".join(locs) if isinstance(locs, list) and locs else \
            (r.get("location") or r.get("cityStateCountry") or r.get("city") or "")
        if jid:
            out.append(Job(company=company, job_id=jid, title=r.get("title") or "", location=loc,
                           posted=(r.get("postedDate") or "")[:10], url=f"{origin}/us/en/job/{jid}"))
    return out


async def fetch(client, target) -> list[Job]:
    jobs: dict[str, Job] = {}
    for url in [target.params["api"], *(target.params.get("more") or [])]:
        p = urlsplit(url)
        for j in parse(target.company, await get_text(client, url), f"{p.scheme}://{p.netloc}"):
            jobs.setdefault(j.job_id, j)
    return list(jobs.values())
