"""Server-rendered job boards with `div.card-job` cards (Nutanix, ServiceNow).

The listing is filtered with ?country=India and is newest first; page 1 has 20 jobs.
"""
from __future__ import annotations

from urllib.parse import urljoin

from ...http import get_text
from ...models import Job
from ._common import no_list, parse_html, squash


def parse(company: str, html: str, base_url: str) -> list[Job]:
    tree = parse_html(html)
    if tree.css_first("#js-job-search-results") is None and "card-job" not in html:
        raise no_list(html, "job results container missing")
    out = []
    for card in tree.css("div.card-job"):
        a = card.css_first(".card-title a")
        if a is None:
            continue
        holder = card.css_first("[data-id]")
        jid = card.attributes.get("data-id") or (holder.attributes.get("data-id") if holder else None)
        href = a.attributes.get("href") or ""
        locs = [squash(n.text()) for n in card.css(".job-location-item")] or \
               [squash(n.text()) for n in card.css(".job-meta-location")]
        loc = "; ".join(l for l in locs if l)
        if loc and "india" not in loc.lower():
            loc += ", India"   # the listing is already filtered to India
        url = urljoin(base_url, href)
        out.append(Job(company=company, job_id=str(jid or url), title=squash(a.text()), location=loc, url=url))
    return out


async def fetch(client, target) -> list[Job]:
    url = target.params["api"]
    return parse(target.company, await get_text(client, url), url)
