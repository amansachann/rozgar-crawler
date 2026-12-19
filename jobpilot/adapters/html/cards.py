"""Plain server-rendered lists: every job is a link whose URL matches `link_pattern`
(first group = job id) and whose card or row also holds the location text. NatWest, SAP."""
from __future__ import annotations

import re
from urllib.parse import urljoin

from ...http import get_text
from ...models import Job
from ._common import no_list, parse_html, squash


def parse(company: str, html: str, base_url: str, link_pattern: str) -> list[Job]:
    pat = re.compile(link_pattern)
    links: dict[str, list] = {}
    for a in parse_html(html).css("a[href]"):
        if (m := pat.search(a.attributes.get("href") or "")):
            links.setdefault(m.group(1), []).append(a)
    if not links:
        raise no_list(html, "no job links")
    out = []
    for jid, anchors in links.items():
        a = next((x for x in anchors if squash(x.text())), anchors[0])
        title = squash(a.text(separator=" "))
        # climb to the biggest element that still holds only this job
        card = a
        while (up := card.parent) is not None and up.tag not in ("body", "html"):
            ids = {m.group(1) for x in up.css("a[href]") if (m := pat.search(x.attributes.get("href") or ""))}
            if ids - {jid}:
                break
            card = up
        rest = squash(card.text(separator=" ")).replace(title, " ")
        if (m := re.search(r"Locations\s*:\s*(.+?)\s*(?:Display Date|Work Pattern|$)", rest)):   # SAP
            rest = m.group(1)
        out.append(Job(company=company, job_id=jid, title=title, location=squash(rest)[:120],
                       url=urljoin(base_url, a.attributes["href"])))
    return out


async def fetch(client, target) -> list[Job]:
    """`api` is page 1; `more` lists further page URLs."""
    jobs: dict[str, Job] = {}
    for i, url in enumerate([target.params["api"], *(target.params.get("more") or [])]):
        for j in parse(target.company, await get_text(client, url), url, target.params["link_pattern"]):
            jobs.setdefault(j.job_id, j)
    return list(jobs.values())
