"""Helpers shared by the HTML-site adapters."""
from __future__ import annotations

import json
import re

from selectolax.lexbor import LexborHTMLParser

from ...http import FetchError, looks_blocked


def parse_html(text: str) -> LexborHTMLParser:
    return LexborHTMLParser(text)


def squash(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def next_data(html: str) -> dict:
    m = re.search(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', html, re.S)
    if not m:
        raise no_list(html, "__NEXT_DATA__ not found")
    return json.loads(m.group(1))


def no_list(html: str, what: str) -> FetchError:
    """Error for a page that did not contain the expected job list."""
    if looks_blocked(html):
        return FetchError(f"block page ({what})")
    return FetchError(f"unexpected page layout: {what}")
