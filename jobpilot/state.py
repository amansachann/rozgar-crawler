"""state/seen.json, state/health.json and state/meta.json.

Only job ids, dates, counts and error reasons are stored; nothing secret.

seen.json   {company: {job_id: {"first_seen": iso, "last_seen": "YYYY-MM-DD"}}}
health.json {company: {last_ok, last_status, fails_in_a_row, last_error, jobs_returned, skip_until}}
meta.json   {"last_digest_date": "YYYY-MM-DD", "new_by_day": {"YYYY-MM-DD": n}}   (IST dates)
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .config import ROOT

STATE_DIR = ROOT / "state"
IST = timezone(timedelta(hours=5, minutes=30))
PRUNE_DAYS = 60
KEEP_DAY_STATS = 21


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None


def ist_date(dt: datetime) -> str:
    return dt.astimezone(IST).strftime("%Y-%m-%d")


def _read(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


class State:
    def __init__(self, state_dir: Path = STATE_DIR):
        self.dir = state_dir
        self.seen: dict[str, dict[str, dict[str, str]]] = _read(state_dir / "seen.json")
        self.health: dict[str, dict[str, Any]] = _read(state_dir / "health.json")
        self.meta: dict[str, Any] = _read(state_dir / "meta.json")

    def save(self) -> None:
        _write(self.dir / "seen.json", self.seen)
        _write(self.dir / "health.json", self.health)
        _write(self.dir / "meta.json", self.meta)

    # ---------------- seen ----------------
    def is_baseline(self, company: str) -> bool:
        """True the first time a company is polled successfully."""
        return company not in self.seen

    def new_ids(self, company: str, job_ids: list[str]) -> list[str]:
        known = self.seen.get(company, {})
        return [j for j in job_ids if j not in known]

    def mark_seen(self, company: str, job_ids: list[str], now: datetime) -> None:
        bucket = self.seen.setdefault(company, {})
        today = ist_date(now)
        for jid in job_ids:
            entry = bucket.get(jid)
            if entry is None:
                bucket[jid] = {"first_seen": iso(now), "last_seen": today}
            elif entry.get("last_seen") != today:
                entry["last_seen"] = today

    def touch_company(self, company: str) -> None:
        self.seen.setdefault(company, {})

    def prune(self, company: str, now: datetime, days: int = PRUNE_DAYS) -> int:
        """Drop ids of `company` not seen for `days`. Only call after a successful poll."""
        cutoff = ist_date(now - timedelta(days=days))
        bucket = self.seen.get(company, {})
        old = [j for j, e in bucket.items() if (e.get("last_seen") or "") < cutoff]
        for j in old:
            del bucket[j]
        return len(old)

    # ---------------- health ----------------
    def in_cooldown(self, company: str, now: datetime) -> bool:
        until = parse_iso(self.health.get(company, {}).get("skip_until"))
        return until is not None and now < until

    def record_ok(self, company: str, jobs_returned: int, now: datetime) -> dict:
        h = self.health.setdefault(company, {})
        prev_fails = int(h.get("fails_in_a_row") or 0)
        h.update(last_ok=iso(now), last_status="OK", fails_in_a_row=0,
                 last_error="", jobs_returned=jobs_returned)
        h.pop("skip_until", None)
        return {"prev_fails": prev_fails}

    def record_fail(self, company: str, error: str, now: datetime, rate_limited: bool = False) -> int:
        h = self.health.setdefault(company, {})
        fails = int(h.get("fails_in_a_row") or 0) + 1
        h.update(last_status="FAIL", fails_in_a_row=fails, last_error=error[:300], jobs_returned=0)
        h.setdefault("last_ok", None)
        if rate_limited:
            h["skip_until"] = iso(now + timedelta(hours=1))
        return fails

    # ---------------- meta / digest ----------------
    def add_new_count(self, n: int, now: datetime) -> None:
        if n <= 0:
            return
        days = self.meta.setdefault("new_by_day", {})
        d = ist_date(now)
        days[d] = int(days.get(d, 0)) + n
        cutoff = ist_date(now - timedelta(days=KEEP_DAY_STATS))
        for k in [k for k in days if k < cutoff]:
            del days[k]

    def new_today(self, now: datetime) -> int:
        return int(self.meta.get("new_by_day", {}).get(ist_date(now), 0))

    def new_last_7_days(self, now: datetime) -> int:
        cutoff = ist_date(now - timedelta(days=6))
        return sum(int(v) for k, v in self.meta.get("new_by_day", {}).items() if k >= cutoff)

    def digest_due(self, now: datetime, hour_ist: int = 21) -> bool:
        local = now.astimezone(IST)
        return local.hour >= hour_ist and self.meta.get("last_digest_date") != ist_date(now)

    def mark_digest_sent(self, now: datetime) -> None:
        self.meta["last_digest_date"] = ist_date(now)
