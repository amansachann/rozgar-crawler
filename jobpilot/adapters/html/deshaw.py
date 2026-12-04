"""D. E. Shaw India: every open role is in the page's __NEXT_DATA__ (regularJobs)."""
from __future__ import annotations

from ...http import get_text, require
from ...models import Job
from ._common import next_data


def parse(company: str, html: str) -> list[Job]:
    props = (next_data(html).get("props") or {}).get("pageProps") or {}
    jobs = props.get("regularJobs")
    require(isinstance(jobs, list), "deshaw regularJobs")
    out = []
    for j in jobs:
        jid = j.get("id")
        if not jid:
            continue
        slug = (j.get("data") or {}).get("jobUrl") or ""
        offices = [o.get("name") for o in j.get("office") or [] if o.get("name")]
        loc = "; ".join(offices)
        out.append(Job(company=company, job_id=str(jid), title=j.get("displayName") or "",
                       location=f"{loc}, India" if loc else "India",
                       url=f"https://www.deshawindia.com/careers/{slug}" if slug else "https://www.deshawindia.com/careers"))
    return out


async def fetch(client, target) -> list[Job]:
    return parse(target.company, await get_text(client, target.params["url"]))
