"""Radancy TalentBrew career sites (Optum/UHG, Intuit, Disney): server-rendered results list."""
from __future__ import annotations

import re
from urllib.parse import urljoin

from ...http import request
from ...models import Job
from ._common import no_list, parse_html, squash

_CITY = re.compile(r"/job/([^/]+)/[^/]+/\d+/\d+")   # /en/job/bengaluru/staff-engineer/47263/123


def parse(company: str, html: str, base_url: str) -> tuple[list[Job], int]:
    tree = parse_html(html)
    box = tree.css_first("#search-results")
    if box is None:
        raise no_list(html, "#search-results missing")
    try:
        # 0 = the site does not say (Palo Alto Networks); fetch() then reads until a page adds nothing
        total_pages = int(box.attributes.get("data-total-pages") or 0)
    except ValueError:
        total_pages = 0
    out = []
    for a in tree.css("#search-results-list a[data-job-id]"):
        href = a.attributes.get("href") or ""
        url = urljoin(base_url, href)
        # the last path segment is the stable TalentBrew job id
        jid = href.rstrip("/").rsplit("/", 1)[-1] or a.attributes.get("data-job-id")
        title = a.css_first("h2, h3")
        loc = a.css_first(".job-location")
        date = a.css_first(".job-date-posted")
        place = squash(loc.text()) if loc else ""
        if not place and (m := _CITY.search(href)):
            place = m.group(1).replace("-", " ").title()
        out.append(Job(company=company, job_id=str(jid), title=squash(title.text() if title else a.text()),
                       location=place, posted=squash(date.text()) if date else "",
                       url=url))
    return out, total_pages


async def fetch(client, target) -> list[Job]:
    """Reads page 1 of the configured URL, plus ?p=2.. up to `pages` (sites that are not
    sorted newest first need every page)."""
    max_pages = int(target.params.get("pages", 1))
    resp = await request(client, "GET", target.params["url"])
    final_url = str(resp.url)              # TalentBrew sometimes redirects to a /search-jobs?... URL
    batch, total_pages = parse(target.company, resp.text, final_url)
    jobs = {j.job_id: j for j in batch}
    for page in range(2, min(max_pages, total_pages or max_pages) + 1):
        page_url = f"{final_url}{'&' if '?' in final_url else '?'}p={page}"
        batch, _ = parse(target.company, (await request(client, "GET", page_url)).text, final_url)
        before = len(jobs)
        for j in batch:
            jobs.setdefault(j.job_id, j)
        if len(jobs) == before:
            break
    return list(jobs.values())
