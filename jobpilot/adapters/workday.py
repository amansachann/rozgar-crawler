"""Workday CXS API: POST https://{host}/wday/cxs/{tenant}/{site}/jobs"""
from __future__ import annotations

import re

from ..http import post_json, require
from ..models import Job

QUERIES = ("software engineer India", "java India")
# Some tenants (e.g. TSYS) return nothing for multi-word searches. When every query
# comes back empty, one extra plain search is made.
FALLBACK_QUERY = "India"
PAGE = 20          # Workday's max page size
MAX_RESULTS = 60   # per query
_MULTI = re.compile(r"^\s*(\d+)\s+Locations?\s*$", re.I)
_REQ = re.compile(r"_([A-Za-z0-9][A-Za-z0-9-]*)$")


def _job_from_posting(company: str, host: str, site: str, p: dict) -> Job | None:
    path = p.get("externalPath") or ""
    title = p.get("title") or ""
    if not path or not title:
        return None
    m = _REQ.search(path)
    job_id = m.group(1) if m else path
    seg = path.split("/")[2] if path.count("/") >= 3 else ""
    # "/job/Pune-India/Some-Title_R-123" -> "Pune India"
    path_loc = re.sub(r"-+", " ", seg).strip()
    loc = p.get("locationsText") or path_loc   # some tenants (Nationwide) omit locationsText
    multi = False
    mm = _MULTI.match(loc)
    if mm:
        extra = int(mm.group(1)) - 1
        loc = f"{path_loc} (+{extra} more)" if path_loc else loc
        multi = True
    return Job(company=company, job_id=job_id, title=title, location=loc,
               posted=p.get("postedOn") or "", url=f"https://{host}/{site}{path}",
               multi_location=multi)


async def fetch(client, target) -> list[Job]:
    host = target.params.get("host") or target.params["workday_host"]
    site = str(target.params.get("site") or target.params["workday_site"])
    queries = target.params.get("queries") or QUERIES
    tenant = host.split(".")[0]
    url = f"https://{host}/wday/cxs/{tenant}/{site}/jobs"
    jobs: dict[str, Job] = {}
    for query in queries:
        await _search(client, url, target.company, host, site, query, jobs)
    if not jobs and not target.params.get("queries"):
        await _search(client, url, target.company, host, site, FALLBACK_QUERY, jobs)
    return list(jobs.values())


async def _search(client, url, company, host, site, query, jobs: dict[str, Job]) -> None:
    """One text search, paginated up to MAX_RESULTS; adds jobs into `jobs` by id."""
    total = None
    offset = 0
    while offset < MAX_RESULTS:
        body = {"appliedFacets": {}, "limit": PAGE, "offset": offset, "searchText": query}
        data = await post_json(client, url, body)
        require(isinstance(data, dict) and isinstance(data.get("jobPostings"), list), "workday jobPostings")
        postings = data["jobPostings"]
        if total is None:
            total = int(data.get("total") or 0)
        for p in postings:
            job = _job_from_posting(company, host, site, p)
            if job and job.job_id not in jobs:
                jobs[job.job_id] = job
        offset += PAGE
        if len(postings) < PAGE or offset >= total:
            break
