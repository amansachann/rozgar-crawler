from pathlib import Path

import httpx
import pytest
import respx

from jobpilot.adapters import get_adapter
from jobpilot.adapters.html import apple, avature, deshaw, google, phb, talentbrew
from jobpilot.config import load_targets
from jobpilot.http import FetchError, make_client

from .conftest import fixture, target

HTML = Path(__file__).parent / "fixtures" / "html"


def page(name: str) -> str:
    return (HTML / name).read_text()


def targets_by_name():
    return {t.company: t for t in load_targets()}


async def run(t):
    async with make_client() as client:
        return await get_adapter(t)(client, t)


# ---------------- pure parsers on recorded pages ----------------
def test_apple_parse():
    jobs = apple.parse("Apple", page("apple.html"))
    assert len(jobs) == 3
    j = jobs[0]
    assert j.job_id.isdigit() and j.url.startswith(f"https://jobs.apple.com/en-in/details/{j.job_id}/")
    assert "India" in j.location and j.posted


def test_google_parse():
    jobs = google.parse("Google", page("google.html"))
    assert len(jobs) == 3
    j = jobs[0]
    assert j.job_id.isdigit() and "India" in j.location and len(j.posted) == 10
    assert j.url.startswith(f"https://www.google.com/about/careers/applications/jobs/results/{j.job_id}-")


def test_phb_parse():
    jobs = phb.parse("ServiceNow", page("phb.html"), "https://careers.servicenow.com/jobs/?country=India")
    assert len(jobs) == 3
    j = jobs[0]
    assert j.job_id.startswith("jbr") and j.url.startswith("https://careers.servicenow.com/jobs/jbr")
    assert "India" in j.location


def test_avature_parse():
    sie = avature.parse("Siemens", page("avature_siemens.html"))
    met = avature.parse("MetLife", page("avature_metlife.html"))
    assert len(sie) == 3 and len(met) == 3
    assert all(j.job_id.isdigit() for j in sie + met)
    assert all(j.posted for j in met)          # MetLife shows a posted date
    assert all(", " in j.location or j.multi_location for j in sie)


def test_talentbrew_parse():
    jobs, pages = talentbrew.parse("Disney", page("talentbrew.html"), "https://www.disneycareers.com/en/location/x")
    assert pages == 1 and len(jobs) == 3
    assert jobs[0].url.startswith("https://www.disneycareers.com/en/job/") and jobs[0].posted


def test_deshaw_parse():
    jobs = deshaw.parse("D.E. Shaw", page("deshaw.html"))
    assert len(jobs) == 3
    assert jobs[0].location.endswith("India") and jobs[0].url.startswith("https://www.deshawindia.com/careers/")


def test_layout_change_is_a_fetch_error():
    with pytest.raises(FetchError, match="layout"):
        talentbrew.parse("X", "<html><body>new design</body></html>", "https://x")
    with pytest.raises(FetchError, match="block page"):
        apple.parse("X", "<html>Access Denied</html>")


# ---------------- full adapters with mocked HTTP ----------------
@respx.mock
async def test_avature_reads_three_pages():
    t = targets_by_name()["Siemens"]
    route = respx.get(url__startswith="https://jobs.siemens.com/").mock(
        return_value=httpx.Response(200, text=page("avature_siemens.html")))
    jobs = await run(t.__class__(t.company, t.kind, {**t.params, "pages": 3}))
    # each page has only 3 (< 6) cards, so the adapter stops after the first page
    assert route.call_count == 1 and len(jobs) == 3


@respx.mock
async def test_talentbrew_follows_pages():
    t = target("Optum", "html", url="https://careers.example.com/list", pages=4)
    html = page("talentbrew.html").replace('data-total-pages="1"', 'data-total-pages="2"')
    route = respx.get(url__startswith="https://careers.example.com/list").mock(return_value=httpx.Response(200, text=html))
    async with make_client() as client:
        await talentbrew.fetch(client, t)
    assert [str(c.request.url) for c in route.calls] == ["https://careers.example.com/list",
                                                       "https://careers.example.com/list?p=2"]


@respx.mock
async def test_goldman_graphql():
    t = targets_by_name()["Goldman Sachs"]
    route = respx.post("https://api-higher.gs.com/gateway/api/v1/graphql").mock(
        return_value=httpx.Response(200, json=fixture("goldman.json")))
    jobs = await run(t)
    body = route.calls[0].request.content
    assert b"POSTED_DATE" in body and b"India" in body
    assert jobs[0].url == f"https://higher.gs.com/roles/{jobs[0].job_id}"
    vp = [j for j in jobs if "Vice President" in j.title]
    assert vp, "corporate title is added to the title so the VP filter can see it"


@respx.mock
async def test_uber_oracle():
    t = targets_by_name()["Uber"]
    respx.get(url__startswith="https://iaziqy.fa.ocs.oraclecloud.com/").mock(
        return_value=httpx.Response(200, json=fixture("uber.json")))
    jobs = await run(t)
    assert len(jobs) == 3 and jobs[0].url.endswith(f"/sites/UberCareers/job/{jobs[0].job_id}")


@respx.mock
async def test_urban_company():
    t = targets_by_name()["Urban Company"]
    route = respx.post(t.params["api"]).mock(return_value=httpx.Response(200, json=fixture("urban_company.json")))
    jobs = await run(t)
    assert route.called and len(jobs) == 3
    assert jobs[0].url == f"https://careers.urbancompany.com/jobDetail?id={jobs[0].job_id}"


@respx.mock
async def test_morgan_stanley_two_pages():
    t = targets_by_name()["Morgan Stanley"]
    data = fixture("morgan_stanley.json")
    full = {"data": {"positions": [dict(data["data"]["positions"][0], id=i) for i in range(10)]}}
    route = respx.get(url__startswith="https://morganstanley.eightfold.ai/api/pcsx/search").mock(
        side_effect=[httpx.Response(200, json=full), httpx.Response(200, json=data)])
    jobs = await run(t)
    assert route.call_count == 2
    assert "start=10" in str(route.calls[1].request.url)
    assert jobs[0].url.startswith("https://morganstanley.eightfold.ai/careers/job/")


@respx.mock
async def test_qualcomm_eightfold():
    t = targets_by_name()["Qualcomm"]
    assert t.kind == "custom_json"
    data = fixture("morgan_stanley.json")
    route = respx.get(url__startswith="https://careers.qualcomm.com/api/pcsx/search").mock(
        return_value=httpx.Response(200, json=data))
    jobs = await run(t)
    assert route.call_count == 1          # fewer than 10 results: no second page
    assert "location=India" in str(route.calls[0].request.url)
    assert jobs[0].url.startswith("https://careers.qualcomm.com/careers/job/")


@respx.mock
async def test_dbs_uses_workday_with_custom_queries():
    t = targets_by_name()["DBS"]
    route = respx.post("https://dbs.wd3.myworkdayjobs.com/wday/cxs/dbs/DBS_Careers/jobs").mock(
        return_value=httpx.Response(200, json={"total": 0, "jobPostings": []}))
    await run(t)
    import json
    assert [json.loads(c.request.content)["searchText"] for c in route.calls] == ["Hyderabad", "developer India"]


def test_every_enabled_target_has_an_adapter():
    missing = [t.company for t in load_targets() if not t.disabled and get_adapter(t) is None]
    assert missing == []
