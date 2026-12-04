"""SmartRecruiters: GET https://api.smartrecruiters.com/v1/companies/{id}/postings"""
from __future__ import annotations

from ..http import get_json, require
from ..models import Job

PAGE = 100
MAX_PAGES = 5


async def fetch(client, target) -> list[Job]:
    cid = target.params["id"]
    out: list[Job] = []
    offset = 0
    for _ in range(MAX_PAGES):
        # country=in is applied server side; we still check it below.
        data = await get_json(client, f"https://api.smartrecruiters.com/v1/companies/{cid}/postings",
                              params={"limit": PAGE, "offset": offset, "country": "in"})
        require(isinstance(data, dict) and isinstance(data.get("content"), list), "smartrecruiters content[]")
        for j in data["content"]:
            loc = j.get("location") or {}
            if (loc.get("country") or "").lower() != "in":
                continue
            text = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), "India") if x)
            if loc.get("remote"):
                text += " (Remote)"
            jid = str(j.get("id") or "")
            out.append(Job(company=target.company, job_id=jid, title=j.get("name") or "", location=text,
                           posted=(j.get("releasedDate") or "")[:10],
                           url=f"https://jobs.smartrecruiters.com/{cid}/{jid}"))
        offset += PAGE
        if offset >= int(data.get("totalFound") or 0) or not data["content"]:
            break
    return out
