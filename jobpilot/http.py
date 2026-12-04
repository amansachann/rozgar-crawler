"""Shared HTTP client and request helpers.

Every adapter goes through get_json/post_json/get_text so retries, 429 handling and
block-page detection behave the same everywhere.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
TIMEOUT = 20.0
RETRIES = 2                 # retries after the first attempt, on 5xx / timeouts
BACKOFF = (1.5, 4.0)        # seconds before retry 1 and 2

BLOCK_MARKERS = (
    "captcha", "access denied", "are you a robot", "cf-chl", "just a moment...",
    "request unsuccessful", "incapsula", "akamai", "please try again later",
    "pardon our interruption", "perimeterx",
)


class FetchError(Exception):
    """Request failed, or the response was not a usable job list."""


class RateLimited(FetchError):
    """Got HTTP 429. The company is skipped for an hour."""


def make_client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        timeout=TIMEOUT,
        follow_redirects=True,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Language": "en-US,en;q=0.9",
        },
        limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
    )


async def request(client: httpx.AsyncClient, method: str, url: str, **kw) -> httpx.Response:
    last: Exception | None = None
    for attempt in range(RETRIES + 1):
        if attempt:
            await asyncio.sleep(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
        try:
            resp = await client.request(method, url, **kw)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = FetchError(f"{type(exc).__name__} ({_host(url)})")
            continue
        if resp.status_code == 429:
            raise RateLimited(f"HTTP 429 rate limited ({_host(url)})")
        if resp.status_code >= 500:
            last = FetchError(f"HTTP {resp.status_code} ({_host(url)})")
            continue
        if resp.status_code >= 400:
            raise FetchError(f"HTTP {resp.status_code} ({_host(url)})")
        return resp
    assert last is not None
    raise last


def _host(url: str) -> str:
    try:
        return httpx.URL(url).host
    except Exception:
        return "?"


def looks_blocked(text: str) -> bool:
    head = text[:5000].lower()
    return any(m in head for m in BLOCK_MARKERS)


def parse_json(resp: httpx.Response) -> Any:
    text = resp.text
    try:
        return json.loads(text)
    except ValueError:
        if looks_blocked(text):
            raise FetchError(f"block page instead of JSON ({_host(str(resp.url))})")
        raise FetchError(f"response is not JSON ({_host(str(resp.url))})")


async def get_json(client, url: str, **kw) -> Any:
    headers = {"Accept": "application/json", **kw.pop("headers", {})}
    return parse_json(await request(client, "GET", url, headers=headers, **kw))


async def post_json(client, url: str, body: Any, **kw) -> Any:
    headers = {"Accept": "application/json", **kw.pop("headers", {})}
    return parse_json(await request(client, "POST", url, json=body, headers=headers, **kw))


async def get_text(client, url: str, **kw) -> str:
    resp = await request(client, "GET", url, **kw)
    return resp.text


def require(cond: bool, what: str) -> None:
    """Raise a parse error when the response is not shaped like a job list."""
    if not cond:
        raise FetchError(f"unexpected response shape: {what}")
