import json

import httpx
import pytest
import respx

from jobpilot.adapters import ashby, greenhouse, lever, smartrecruiters, workday
from jobpilot.adapters.custom import amazon, atlassian, jpmc, microsoft
from jobpilot.http import FetchError, RateLimited, make_client

from .conftest import fixture, target

pytestmark = pytest.mark.asyncio


async def run(fetch, t):
    async with make_client() as client:
        return await fetch(client, t)


@respx.mock
async def test_workday_two_queries_merged_and_links():
    url = "https://mastercard.wd1.myworkdayjobs.com/wday/cxs/mastercard/CorporateCareers/jobs"
    page = fixture("workday.json")
    page["total"] = 5
    java_page = {"total": 2, "jobPostings": [
        page["jobPostings"][0],  # duplicate of query 1, merged by id
        {"title": "Java Developer", "externalPath": "/job/Chennai-India/Java-Developer_R-1",
         "locationsText": "2 Locations", "postedOn": "Posted 3 Days Ago", "bulletFields": ["R-1"]},
    ]}
    route = respx.post(url).mock(side_effect=[httpx.Response(200, json=page), httpx.Response(200, json=java_page)])
    jobs = await run(workday.fetch, target("Mastercard", "workday",
                                           host="mastercard.wd1.myworkdayjobs.com", site="CorporateCareers"))
    assert route.call_count == 2
    bodies = [json.loads(c.request.content) for c in route.calls]
    assert [b["searchText"] for b in bodies] == ["software engineer India", "java India"]
    assert bodies[0] == {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": "software engineer India"}
    by_id = {j.job_id: j for j in jobs}
    assert len(jobs) == 6
    j = by_id["R-274374"]
    assert j.title == "Senior Software Engineer" and j.location == "Pune, India" and j.posted == "Posted Today"
    assert j.url == "https://mastercard.wd1.myworkdayjobs.com/CorporateCareers/job/Pune-India/Senior-Software-Engineer_R-274374"
    multi = by_id["R-1"]
    assert multi.multi_location and multi.location == "Chennai India (+1 more)"


@respx.mock
async def test_workday_paginates_to_60():
    url = "https://x.wd1.myworkdayjobs.com/wday/cxs/x/S/jobs"

    def page(request):
        off = json.loads(request.content)["offset"]
        posts = [{"title": f"SE {off+i}", "externalPath": f"/job/Pune/SE_R-{off+i}", "locationsText": "Pune"}
                 for i in range(20)]
        return httpx.Response(200, json={"total": 500, "jobPostings": posts})

    route = respx.post(url).mock(side_effect=page)
    jobs = await run(workday.fetch, target("X", "workday", host="x.wd1.myworkdayjobs.com", site="S"))
    assert route.call_count == 6   # 3 pages x 2 queries
    assert len(jobs) == 60


@respx.mock
async def test_workday_missing_location_uses_path_and_fallback_query():
    url = "https://nw.wd1.myworkdayjobs.com/wday/cxs/nw/S/jobs"
    posting = {"title": "Specialist, Software Engineer - India",
               "externalPath": "/job/Telangana---Hyderabad-Building-No-14/Specialist--Software-Engineer_101545-1"}
    route = respx.post(url).mock(side_effect=[
        httpx.Response(200, json={"total": 0, "jobPostings": []}),
        httpx.Response(200, json={"total": 0, "jobPostings": []}),
        httpx.Response(200, json={"total": 1, "jobPostings": [posting]}),
    ])
    jobs = await run(workday.fetch, target("NW", "workday", host="nw.wd1.myworkdayjobs.com", site="S"))
    assert route.call_count == 3
    assert json.loads(route.calls[2].request.content)["searchText"] == "India"
    assert jobs[0].location == "Telangana Hyderabad Building No 14" and jobs[0].job_id == "101545-1"


@respx.mock
async def test_workday_bad_shape_is_fetch_error():
    respx.post("https://x.wd1.myworkdayjobs.com/wday/cxs/x/S/jobs").mock(return_value=httpx.Response(200, json={"errorCode": "x"}))
    with pytest.raises(FetchError):
        await run(workday.fetch, target("X", "workday", host="x.wd1.myworkdayjobs.com", site="S"))


@respx.mock
async def test_greenhouse():
    respx.get("https://boards-api.greenhouse.io/v1/boards/databricks/jobs").mock(
        return_value=httpx.Response(200, json=fixture("greenhouse.json")))
    jobs = await run(greenhouse.fetch, target("Databricks", "greenhouse", token="databricks"))
    assert len(jobs) == 8
    j = next(j for j in jobs if j.job_id == "8637736002")
    assert j.location == "Remote - India" and j.url.startswith("https://") and j.posted


@respx.mock
async def test_lever():
    respx.get("https://api.lever.co/v0/postings/coupa?mode=json").mock(
        return_value=httpx.Response(200, json=fixture("lever.json")))
    jobs = await run(lever.fetch, target("Coupa", "lever", slug="coupa"))
    assert len(jobs) == 8
    j = jobs[1]
    assert "Bangalore" in j.location and j.url.startswith("https://jobs.lever.co/coupa/")
    assert len(j.posted) == 10  # YYYY-MM-DD


@respx.mock
async def test_ashby():
    respx.get("https://api.ashbyhq.com/posting-api/job-board/headout").mock(
        return_value=httpx.Response(200, json=fixture("ashby.json")))
    jobs = await run(ashby.fetch, target("Headout", "ashby", org="headout"))
    assert len(jobs) == 8
    j = next(j for j in jobs if j.title == "Staff Engineer, Backend")
    assert "Bengaluru" in j.location and j.url.startswith("https://jobs.ashbyhq.com/headout/")


@respx.mock
async def test_smartrecruiters_country_filter_and_link():
    data = fixture("smartrecruiters.json")
    data["content"][0]["location"]["country"] = "us"   # must be dropped
    route = respx.get("https://api.smartrecruiters.com/v1/companies/PHONEPELIMITED/postings").mock(
        return_value=httpx.Response(200, json=data))
    jobs = await run(smartrecruiters.fetch, target("PhonePe", "smartrecruiters", id="PHONEPELIMITED"))
    assert route.calls[0].request.url.params["country"] == "in"
    assert len(jobs) == 7
    assert jobs[0].url == f"https://jobs.smartrecruiters.com/PHONEPELIMITED/{jobs[0].job_id}"


@respx.mock
async def test_amazon():
    url = "https://www.amazon.jobs/en/search.json?base_query=sde"
    respx.get(url).mock(return_value=httpx.Response(200, json=fixture("amazon.json")))
    jobs = await run(amazon.fetch, target("Amazon", "custom_json", url=url))
    assert jobs[0].job_id == "10620731"
    assert jobs[0].url == "https://www.amazon.jobs/en/jobs/10620731/software-development-engineer-ii-amazon-business"
    assert jobs[0].location == "Hyderabad, Telangana, IND"


@respx.mock
async def test_jpmc():
    url = "https://jpmc.fa.oraclecloud.com/hcmRestApi/resources/latest/recruitingCEJobRequisitions?x=1"
    respx.get(url).mock(return_value=httpx.Response(200, json=fixture("jpmc.json")))
    jobs = await run(jpmc.fetch, target("JPMorgan Chase", "custom_json", url=url))
    assert len(jobs) == 8 and jobs[0].job_id == "210812503"
    assert jobs[0].url.endswith("/sites/CX_1001/job/210812503")


@respx.mock
async def test_atlassian():
    url = "https://www.atlassian.com/endpoint/careers/listings"
    respx.get(url).mock(return_value=httpx.Response(200, json=fixture("atlassian.json")))
    jobs = await run(atlassian.fetch, target("Atlassian", "custom_json", url=url))
    assert len(jobs) == 8
    assert jobs[0].url == "https://www.atlassian.com/company/careers/details/25481"


@respx.mock
async def test_microsoft_parses_and_reports_block():
    url = "https://apply.careers.microsoft.com/api/pcsx/search?q=1"
    respx.get(url).mock(return_value=httpx.Response(200, json=fixture("microsoft.json")))
    jobs = await run(microsoft.fetch, target("Microsoft", "custom_json", url=url))
    assert jobs[0].title == "Software Engineer II"
    assert jobs[0].url == "https://apply.careers.microsoft.com/careers/job/1970393556750001"

    respx.get(url).mock(return_value=httpx.Response(429, text="Please try again later"))
    with pytest.raises(RateLimited):
        await run(microsoft.fetch, target("Microsoft", "custom_json", url=url))


@respx.mock
async def test_block_page_and_retries(monkeypatch):
    monkeypatch.setattr("jobpilot.http.BACKOFF", (0, 0))
    url = "https://boards-api.greenhouse.io/v1/boards/x/jobs"
    respx.get(url).mock(return_value=httpx.Response(200, text="<html>Just a moment... captcha</html>"))
    with pytest.raises(FetchError, match="block page"):
        await run(greenhouse.fetch, target("X", "greenhouse", token="x"))

    respx.reset()
    route = respx.get(url).mock(side_effect=[httpx.Response(503), httpx.ReadTimeout("t"),
                                             httpx.Response(200, json={"jobs": []})])
    assert await run(greenhouse.fetch, target("X", "greenhouse", token="x")) == []
    assert route.call_count == 3

    respx.reset()
    route = respx.get(url).mock(return_value=httpx.Response(502))
    with pytest.raises(FetchError, match="HTTP 502"):
        await run(greenhouse.fetch, target("X", "greenhouse", token="x"))
    assert route.call_count == 3   # 1 try + 2 retries
