"""Google Careers: results are embedded in the page as AF_initDataCallback 'ds:1'.

Entry layout (positional): [0] id, [1] title, [9] locations [[text, ...], ...], [12] [created_epoch, nanos].
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone

from ...http import FetchError, get_text, require
from ...models import Job
from ._common import no_list

_DS1 = re.compile(r"AF_initDataCallback\(\{key: 'ds:1', hash: '[^']*', data:(.*?), sideChannel: \{\}\}\);", re.S)


def _slug(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def parse(company: str, html: str) -> list[Job]:
    m = _DS1.search(html)
    if not m:
        raise no_list(html, "Google ds:1 data missing")
    try:
        data = json.loads(m.group(1))
    except ValueError:
        raise FetchError("unexpected response shape: google ds:1 not JSON")
    entries = data[0] if isinstance(data, list) and data else None
    if entries is None:          # no results
        return []
    require(isinstance(entries, list), "google job entries")
    out = []
    for e in entries:
        if not (isinstance(e, list) and len(e) > 9 and isinstance(e[0], str) and isinstance(e[1], str)):
            raise FetchError("unexpected response shape: google job entry")
        locs = [l[0] for l in (e[9] or []) if isinstance(l, list) and l and isinstance(l[0], str)]
        posted = ""
        if len(e) > 12 and isinstance(e[12], list) and e[12] and isinstance(e[12][0], int):
            posted = datetime.fromtimestamp(e[12][0], tz=timezone.utc).strftime("%Y-%m-%d")
        out.append(Job(company=company, job_id=e[0], title=e[1], location="; ".join(locs), posted=posted,
                       url=f"https://www.google.com/about/careers/applications/jobs/results/{e[0]}-{_slug(e[1])}"))
    return out


async def fetch(client, target) -> list[Job]:
    return parse(target.company, await get_text(client, target.params["url"]))
