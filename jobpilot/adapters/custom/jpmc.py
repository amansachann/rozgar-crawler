"""JPMorgan Chase: Oracle HCM recruitingCEJobRequisitions (URL in targets.yaml)."""
from __future__ import annotations

from ...http import get_json, require
from ...models import Job

LINK = "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/{id}"


async def fetch(client, target) -> list[Job]:
    data = await get_json(client, target.params["url"])
    require(isinstance(data, dict) and isinstance(data.get("items"), list), "jpmc items[]")
    reqs = data["items"][0].get("requisitionList") if data["items"] else []
    require(isinstance(reqs, list), "jpmc requisitionList")
    return [Job(company=target.company, job_id=str(r.get("Id")), title=r.get("Title") or "",
                location=r.get("PrimaryLocation") or "", posted=r.get("PostedDate") or "",
                url=LINK.format(id=r.get("Id")))
            for r in reqs if r.get("Id")]
