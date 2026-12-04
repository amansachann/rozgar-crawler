"""Goldman Sachs: higher.gs.com uses a public GraphQL role search."""
from __future__ import annotations

from ...http import post_json, require
from ...models import Job

API = "https://api-higher.gs.com/gateway/api/v1/graphql"
QUERY = """query GetRoles($searchQueryInput: RoleSearchQueryInput!) {
  roleSearch(searchQueryInput: $searchQueryInput) {
    totalCount
    items { roleId corporateTitle jobTitle locations { primary state country city } externalSource { sourceId } }
  }
}"""


def parse(company: str, data) -> list[Job]:
    rs = ((data or {}).get("data") or {}).get("roleSearch") if isinstance(data, dict) else None
    require(isinstance(rs, dict) and isinstance(rs.get("items"), list), "goldman roleSearch.items")
    out = []
    for it in rs["items"]:
        sid = (it.get("externalSource") or {}).get("sourceId") or it.get("roleId")
        if not sid:
            continue
        title = it.get("jobTitle") or ""
        corp = it.get("corporateTitle") or ""
        if corp and corp.lower() not in title.lower():
            title = f"{title} ({corp})"     # lets the VP / Vice President filter see the level
        locs = [", ".join(x for x in (l.get("city"), l.get("country")) if x) for l in it.get("locations") or []]
        out.append(Job(company=company, job_id=str(sid), title=title, location="; ".join(l for l in locs if l),
                       url=f"https://higher.gs.com/roles/{sid}"))
    return out


async def fetch(client, target) -> list[Job]:
    variables = {"searchQueryInput": {
        "page": {"pageSize": 40, "pageNumber": 0},
        "sort": {"sortStrategy": "POSTED_DATE", "sortOrder": "DESC"},
        "filters": [{"filterCategoryType": "LOCATION", "filters": [{"filter": "India", "subFilters": []}]}],
        "experiences": ["EARLY_CAREER", "PROFESSIONAL"],
        "searchTerm": "",
    }}
    data = await post_json(client, API, {"operationName": "GetRoles", "query": QUERY, "variables": variables},
                           headers={"Origin": "https://higher.gs.com"})
    return parse(target.company, data)
