"""Oracle Recruiting Cloud (HCM) requisition search: used by JPMorgan Chase and Uber."""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job


def parse(company: str, data, link_template: str) -> list[Job]:
    require(isinstance(data, dict) and isinstance(data.get("items"), list), "oracle items[]")
    reqs = data["items"][0].get("requisitionList") if data["items"] else []
    require(isinstance(reqs, list), "oracle requisitionList")
    return [Job(company=company, job_id=str(r.get("Id")), title=r.get("Title") or "",
                location=r.get("PrimaryLocation") or "", posted=r.get("PostedDate") or "",
                url=link_template.format(id=r.get("Id")))
            for r in reqs if r.get("Id")]


async def fetch(client, company: str, url: str, link_template: str) -> list[Job]:
    return parse(company, await get_json(client, url), link_template)
