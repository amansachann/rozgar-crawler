"""Apple: jobs.apple.com embeds the search results as JSON (__staticRouterHydrationData).

Note: Apple ignores the `team=software-engineering-SFTWR` filter in the configured URL,
so this reads the newest India roles of every team and lets the title filter decide.
"""
from __future__ import annotations

import json
import re

from ...http import FetchError, get_text
from ...models import Job
from ._common import no_list

_HYDRATION = re.compile(r'__staticRouterHydrationData\s*=\s*JSON\.parse\((".*?")\);', re.S)


def parse(company: str, html: str) -> list[Job]:
    m = _HYDRATION.search(html)
    if not m:
        raise no_list(html, "Apple hydration data missing")
    try:
        data = json.loads(json.loads(m.group(1)))
        results = data["loaderData"]["search"]["searchResults"]
    except (ValueError, KeyError, TypeError) as exc:
        raise FetchError(f"unexpected response shape: apple searchResults ({type(exc).__name__})")
    out = []
    for r in results:
        pid = r.get("positionId") or r.get("id")
        if not pid:
            continue
        locs = []
        for l in r.get("locations") or []:
            parts = [l.get("city"), l.get("stateProvince"), l.get("countryName")]
            locs.append(", ".join(p for p in parts if p) or l.get("name") or "")
        slug = r.get("transformedPostingTitle") or ""
        out.append(Job(company=company, job_id=str(pid), title=r.get("postingTitle") or "",
                       location="; ".join(l for l in locs if l), posted=r.get("postingDate") or "",
                       url=f"https://jobs.apple.com/en-in/details/{pid}/{slug}".rstrip("/")))
    return out


async def fetch(client, target) -> list[Job]:
    url = target.params["url"]
    jobs: dict[str, Job] = {}
    for page in (1, 2):
        batch = parse(target.company, await get_text(client, url if page == 1 else f"{url}&page={page}"))
        for j in batch:
            jobs.setdefault(j.job_id, j)
        if len(batch) < 20:
            break
    return list(jobs.values())
