"""BrassRing "TGnewUI" job boards (UBS): the search page holds its first results as JSON in a
hidden input (#preLoadJSON)."""
from __future__ import annotations

import html as htmllib
import json

from ...http import get_text
from ...models import Job
from ._common import no_list, parse_html


def _find(node, key):
    """First value of `key` anywhere in nested JSON."""
    if isinstance(node, dict):
        if key in node:
            return node[key]
        node = list(node.values())
    if isinstance(node, list):
        for v in node:
            if (hit := _find(v, key)) is not None:
                return hit
    return None


def parse(company: str, html: str) -> list[Job]:
    box = parse_html(html).css_first("#preLoadJSON")
    if box is None:
        raise no_list(html, "#preLoadJSON missing")
    rows = _find(json.loads(box.attributes.get("value") or "{}"), "Job")
    if rows is None:
        raise no_list(html, "no Job list in #preLoadJSON")
    out = []
    for r in rows:
        q = {str(x.get("QuestionName") or "").lower(): str(x.get("Value") or "") for x in r.get("Questions") or []}
        jid = q.get("reqid") or q.get("autoreq") or ""
        loc = "; ".join(dict.fromkeys(v for k, v in q.items()
                                      if v and any(w in k for w in ("city", "location", "country")) or k == "formtext23" and v))
        if jid:
            out.append(Job(company=company, job_id=jid, title=htmllib.unescape(q.get("jobtitle", "")), location=loc,
                           posted=q.get("lastupdated", ""), url=r.get("Link") or ""))
    return out


async def fetch(client, target) -> list[Job]:
    return parse(target.company, await get_text(client, target.params["api"]))
