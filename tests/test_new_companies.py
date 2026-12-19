"""Config and parsing for the companies added on 2026-12-20. Responses are hand-written, not recorded."""
import httpx
import respx

from jobpilot.adapters import get_adapter, rippling
from jobpilot.config import load_filters, load_targets
from jobpilot.filters import Filters
from jobpilot.http import make_client


def test_every_enabled_target_has_an_adapter():
    assert [t.company for t in load_targets() if not t.disabled and get_adapter(t) is None] == []


def test_disabled_targets_have_a_reason():
    assert all(t.reason for t in load_targets() if t.disabled)


def test_rippling_merges_locations():
    row = {"uuid": "a1", "name": "Software Engineer II", "url": "https://ats.rippling.com/rippling/jobs/a1"}
    jobs = rippling.parse("Rippling", [{**row, "workLocation": {"label": "Bangalore, India"}},
                                       {**row, "workLocation": {"label": "San Francisco, CA"}}])
    assert len(jobs) == 1 and jobs[0].location == "Bangalore, India; San Francisco, CA"
    assert Filters(load_filters()).matches(jobs[0])


@respx.mock
async def test_oracle_site_link():
    t = next(t for t in load_targets() if t.company == "BNY")
    respx.get(url__startswith="https://eofe.fa.us2.oraclecloud.com/").mock(return_value=httpx.Response(200, json={
        "items": [{"requisitionList": [{"Id": "7", "Title": "Full-Stack Engineer", "PrimaryLocation": "Pune, MH, India"}]}]}))
    async with make_client() as client:
        jobs = await get_adapter(t)(client, t)
    assert jobs[0].url == "https://eofe.fa.us2.oraclecloud.com/hcmUI/CandidateExperience/en/sites/BNY-Careers/job/7"


def test_new_title_words():
    f = Filters(load_filters())
    for title in ("Software Engr II", "Sr Lead, SW Eng", "Engineer II - Cloud", "Engineer III - Cloud"):
        assert f.title_ok(title), title
    assert not f.title_ok("Technical Support Engineer II")


def test_talentbrew_city_from_url():
    from jobpilot.adapters.html import talentbrew
    html = ('<section id="search-results"><div id="search-results-list"><a data-job-id="1" '
            'href="/en/job/bengaluru/sr-it-software-engineer/47263/1"><h2>Sr IT Software Engineer</h2></a></div></section>')
    jobs, pages = talentbrew.parse("Palo Alto Networks", html, "https://jobs.paloaltonetworks.com/")
    assert pages == 0 and Filters(load_filters()).matches(jobs[0])


@respx.mock
async def test_greenhouse_city_in_custom_field():
    t = next(t for t in load_targets() if t.company == "Cloudflare")
    respx.get(url__startswith="https://boards-api.greenhouse.io/").mock(return_value=httpx.Response(200, json={"jobs": [
        {"id": 1, "title": "Software Engineer", "location": {"name": "Hybrid"}, "absolute_url": "https://x/1",
         "metadata": [{"name": "Job Posting Location", "value": ["Bengaluru, India"]}]}]}))
    async with make_client() as client:
        jobs = await get_adapter(t)(client, t)
    assert jobs[0].location == "Hybrid; Bengaluru, India"
