"""Avature career sites (MetLife, Siemens): server-rendered `article.article--result` cards.

Only 6 jobs per page, so a run reads up to `pages` pages of the newest-first listing.
"""
from __future__ import annotations

import re

from ...http import get_text
from ...models import Job
from ._common import no_list, parse_html, squash

_ID = re.compile(r"/(\d+)/?$")


def parse(company: str, html: str) -> list[Job]:
    tree = parse_html(html)
    if tree.css_first(".list-controls, .section__content__results, article.article--result") is None \
            and "results" not in html.lower():
        raise no_list(html, "Avature result list missing")
    out = []
    for art in tree.css("article.article--result"):
        a = art.css_first("h3 a")
        if a is None:
            continue
        href = a.attributes.get("href") or ""
        m = _ID.search(href)
        loc_node = art.css_first(".list-item-location")
        loc = squash(loc_node.text()) if loc_node else ""
        loc = re.sub(r"\s*,\s*", ", ", loc)
        multi = loc.lower().startswith("multiple locations")
        posted = art.css_first(".list-item-posted")
        out.append(Job(company=company, job_id=m.group(1) if m else href, title=squash(a.text()),
                       location=loc, posted=squash(posted.text()) if posted else "", url=href,
                       multi_location=multi))
    return out


async def fetch(client, target, offset_param: str, page_size: int = 6) -> list[Job]:
    base = target.params["api"]
    pages = int(target.params.get("pages", 3))
    jobs: dict[str, Job] = {}
    for page in range(pages):
        url = base if page == 0 else f"{base}&{offset_param}={page * page_size}"
        batch = parse(target.company, await get_text(client, url))
        for j in batch:
            jobs.setdefault(j.job_id, j)
        if len(batch) < page_size:
            break
    return list(jobs.values())
