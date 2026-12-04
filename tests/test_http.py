import asyncio
import time

import httpx
import pytest
import respx

from jobpilot import http
from jobpilot.config import Target
from jobpilot.http import RateLimited, get_json, make_client
from jobpilot.main import target_domain

WD = "https://acme.wd5.myworkdayjobs.com/wday/cxs/acme/External/jobs"


@respx.mock
async def test_429_retried_once_then_ok():
    route = respx.get(WD).mock(side_effect=[httpx.Response(429, headers={"Retry-After": "0"}),
                                            httpx.Response(200, json={"ok": 1})])
    async with make_client() as c:
        assert await get_json(c, WD) == {"ok": 1}
    assert route.call_count == 2


@respx.mock
async def test_second_429_is_rate_limited_with_hint():
    route = respx.get(WD).mock(return_value=httpx.Response(429, headers={"Retry-After": "0"}))
    async with make_client() as c:
        with pytest.raises(RateLimited, match="retry-after 0"):
            await get_json(c, WD)
    assert route.call_count == 2


@respx.mock
async def test_long_retry_after_is_not_waited_for():
    route = respx.get(WD).mock(return_value=httpx.Response(429, headers={"Retry-After": "3600"}))
    async with make_client() as c:
        with pytest.raises(RateLimited):
            await get_json(c, WD)
    assert route.call_count == 1


@respx.mock
async def test_workday_requests_are_spaced(monkeypatch):
    monkeypatch.setattr(http, "PACED_DOMAINS", {"myworkdayjobs.com": 0.05})
    times = []

    def record(request):
        times.append(time.monotonic())
        return httpx.Response(200, json={})
    respx.get(WD).mock(side_effect=record)
    other = respx.get("https://boards-api.greenhouse.io/x").mock(return_value=httpx.Response(200, json={}))
    async with make_client() as c:
        start = time.monotonic()
        await asyncio.gather(*(get_json(c, WD) for _ in range(4)), get_json(c, "https://boards-api.greenhouse.io/x"))
    times.sort()
    assert all(b - a >= 0.045 for a, b in zip(times, times[1:]))
    assert other.calls[0] and time.monotonic() - start >= 0.14


def test_target_domain():
    assert target_domain(Target("A", "workday", {"host": "a.wd5.myworkdayjobs.com", "site": "X"})) == "myworkdayjobs.com"
    assert target_domain(Target("L", "html", {"url": "https://talent.lowes.com/x",
                                              "workday_host": "lowes.wd5.myworkdayjobs.com"})) == "myworkdayjobs.com"
    assert target_domain(Target("G", "greenhouse", {"token": "stripe"})) is None
