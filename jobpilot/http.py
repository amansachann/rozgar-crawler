"""Shared HTTP client and request helpers.

Every adapter goes through get_json/post_json/get_text so retries, 429 handling and
block-page detection behave the same everywhere.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any

import httpx

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
TIMEOUT = 20.0
RETRIES = 2                 # retries after the first attempt, on 5xx / timeouts
BACKOFF = (1.5, 4.0)        # seconds before retry 1 and 2

RETRY_429_MAX_WAIT = 20.0   # one retry after a 429 if the site asks for at most this long
RETRY_429_DEFAULT = 8.0     # wait before that retry when there is no Retry-After header

# Domains where many companies share one rate limit: every Workday tenant sits behind the
# same myworkdayjobs.com front door, and from GitHub's shared runner IPs a burst of
# parallel searches gets HTTP 429. Requests to these are spaced out across the whole run.
PACED_DOMAINS: dict[str, float] = {"myworkdayjobs.com": 1.0}   # domain -> seconds between requests
_next_slot: dict[str, float] = {}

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


def paced_domain(host: str) -> str | None:
    for domain in PACED_DOMAINS:
        if host == domain or host.endswith("." + domain):
            return domain
    return None


async def _pace(url: str) -> None:
    """Wait for this domain's next free slot. The slot is reserved before sleeping, so
    concurrent callers line up without a lock."""
    domain = paced_domain(_host(url))
    if domain is None:
        return
    now = time.monotonic()
    slot = max(now, _next_slot.get(domain, 0.0))
    _next_slot[domain] = slot + PACED_DOMAINS[domain]
    if slot > now:
        await asyncio.sleep(slot - now)


def _retry_after(resp: httpx.Response) -> float | None:
    value = resp.headers.get("Retry-After", "").strip()
    if not value:
        return RETRY_429_DEFAULT
    try:
        return float(value)
    except ValueError:
        return None   # an HTTP date: treat as "long", don't retry


async def request(client: httpx.AsyncClient, method: str, url: str, **kw) -> httpx.Response:
    last: Exception | None = None
    retried_429 = False
    attempt = 0
    while attempt <= RETRIES:
        if attempt:
            await asyncio.sleep(BACKOFF[min(attempt - 1, len(BACKOFF) - 1)])
        await _pace(url)
        try:
            resp = await client.request(method, url, **kw)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last = FetchError(f"{type(exc).__name__} ({_host(url)})")
            attempt += 1
            continue
        if resp.status_code == 429:
            wait = _retry_after(resp)
            if not retried_429 and wait is not None and wait <= RETRY_429_MAX_WAIT:
                # back off once as asked, then try again; a second 429 means cooldown
                retried_429 = True
                await asyncio.sleep(wait)
                continue
            hint = resp.headers.get("Retry-After")
            raise RateLimited(f"HTTP 429 rate limited ({_host(url)}"
                              + (f", retry-after {hint[:40]}" if hint else "") + ")")
        if resp.status_code >= 500:
            last = FetchError(f"HTTP {resp.status_code} ({_host(url)})")
            attempt += 1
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
