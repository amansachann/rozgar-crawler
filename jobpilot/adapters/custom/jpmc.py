"""JPMorgan Chase: Oracle HCM recruitingCEJobRequisitions (URL in targets.yaml)."""
from __future__ import annotations

from .. import oracle

LINK = "https://jpmc.fa.oraclecloud.com/hcmUI/CandidateExperience/en/sites/CX_1001/job/{id}"


async def fetch(client, target):
    return await oracle.fetch(client, target.company, target.params["url"], LINK)
