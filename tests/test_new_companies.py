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


def test_rotation_and_429_breaker():
    import asyncio
    from datetime import timedelta
    from jobpilot import main
    from jobpilot.config import Target
    from jobpilot.http import RateLimited
    from jobpilot.state import State, now_utc
    import tempfile, pathlib
    ts = [Target(f"W{i}", "workday", {"host": f"w{i}.wd1.myworkdayjobs.com", "site": "x"}) for i in range(20)]
    other = Target("G", "greenhouse", {"token": "g"})
    st = State(pathlib.Path(tempfile.mkdtemp()))
    for i in range(10):
        st.health[f"W{i}"] = {"last_try": f"2026-12-20T00:00:{i:02d}Z"}
    order = [t.company for t in main.order_for_run(ts + [other], st)]
    assert len(order) == len(ts) + 1 and order[-10:] == [f"W{i}" for i in range(10)]   # tried last, go last
    assert main.data_center(ts[0]).endswith("myworkdayjobs.com") and main.data_center(other) is None

    calls = []
    async def limited(client, target):
        calls.append(target.company)
        raise RateLimited("HTTP 429")
    orig, main.get_adapter = main.get_adapter, lambda t: limited
    try:
        res = asyncio.run(main.poll_all(ts))
    finally:
        main.get_adapter = orig
    assert len(calls) <= main.MAX_429_PER_DC + main.PACED_IN_FLIGHT
    assert sum(bool(r.skipped) for r in res) >= 15

    r = main.Result(target=ts[0], error="HTTP 429", rate_limited=True, fails=3)
    now = now_utc()
    assert main.health_alerts([r], st, now) == []
    from jobpilot.state import iso
    st.health["W0"]["last_ok"] = iso(now - timedelta(days=4))
    assert len(main.health_alerts([r], st, now)) == 1


def test_cards_parse():
    from jobpilot.adapters.html import cards
    html = """<ul><li><h3><a href="/jobs/11-java-dev">Java Developer</a></h3><p>Gurugram, India</p></li>
              <li><h3><a href="/jobs/12-analyst">Analyst</a></h3><p>Chennai, India</p></li></ul>"""
    jobs = cards.parse("NatWest Group", html, "https://jobs.natwestgroup.com/x", r"/jobs/(\d+)-")
    assert [(j.job_id, j.title, j.location) for j in jobs] == [
        ("11", "Java Developer", "Gurugram, India"), ("12", "Analyst", "Chennai, India")]
