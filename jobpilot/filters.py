"""Location / role / level matching, driven by filters.yaml."""
from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

from .models import Job


def norm(text: str) -> str:
    text = text.lower().replace("-", " ").replace("_", " ").replace("/", " ")
    return re.sub(r"\s+", " ", text).strip()


def _phrase(p: str) -> str:
    return r"\s+".join(re.escape(w) for w in norm(p).split())


class Filters:
    def __init__(self, cfg: dict[str, Any]):
        loc = cfg.get("locations") or {}
        self.loc_any = [norm(x) for x in loc.get("any_of") or []]
        self.loc_all = [[norm(w) for w in line] for line in loc.get("all_words") or []]
        self.loc_exact = {norm(x) for x in loc.get("exact") or []}
        self.multi_hints = [norm(x) for x in cfg.get("multi_location_india_hints") or ["india"]]
        inc = cfg.get("include_titles") or []
        exc = cfg.get("exclude_titles") or []
        # word-start match for includes, whole-word match for excludes
        self.include_re = re.compile(r"\b(?:" + "|".join(_phrase(p) for p in inc) + r")") if inc else None
        self.exclude_re = re.compile(r"\b(?:" + "|".join(_phrase(p) for p in exc) + r")\b") if exc else None
        self.exceptions = [re.compile(r"\b" + _phrase(p) + r"\b") for p in cfg.get("exclude_exceptions") or []]
        fo = cfg.get("frontend_only") or {}
        fw, fu = fo.get("words") or [], fo.get("unless") or []
        self.fe_re = re.compile(r"\b(?:" + "|".join(_phrase(p) for p in fw) + r")\b") if fw else None
        self.fe_unless_re = re.compile(r"\b(?:" + "|".join(_phrase(p) for p in fu) + r")") if fu else None

    # ---- title ----
    def title_ok(self, title: str) -> bool:
        t = norm(title)
        if self.include_re is None or not self.include_re.search(t):
            return False
        stripped = t
        for ex in self.exceptions:
            stripped = ex.sub(" ", stripped)
        if self.exclude_re is not None and self.exclude_re.search(stripped):
            return False
        if self.fe_re is not None and self.fe_re.search(t):
            if self.fe_unless_re is None or not self.fe_unless_re.search(t):
                return False
        return True

    # ---- location ----
    def location_ok(self, location: str, multi_location: bool = False) -> bool:
        loc = norm(location)
        if not loc:
            return False
        if any(k in loc for k in self.loc_any):
            return True
        if any(all(w in loc for w in line) for line in self.loc_all):
            return True
        if loc in self.loc_exact:
            return True
        # Workday "3 Locations": only the first location is known. Keep it if it is in India,
        # since another location may be a wanted city.
        if multi_location and any(h in loc for h in self.multi_hints):
            return True
        return False

    def matches(self, job: Job) -> bool:
        return self.title_ok(job.title) and self.location_ok(job.location, job.multi_location)


@lru_cache(maxsize=1)
def default_filters() -> Filters:
    from .config import load_filters
    return Filters(load_filters())
