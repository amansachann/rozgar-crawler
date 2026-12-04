"""Builds the Telegram message texts (HTML)."""
from __future__ import annotations

from datetime import datetime
from html import escape

from ..models import Job
from ..state import IST

MAX_LEN = 4000
PRIORITY_CITIES = ("pune", "hyderabad")
BUTTON_LIMIT = 5


def _priority(job: Job) -> int:
    loc = job.location.lower()
    return 0 if any(c in loc for c in PRIORITY_CITIES) else 1


def sort_jobs(jobs: list[Job]) -> list[Job]:
    return sorted(jobs, key=lambda j: (_priority(j), j.company.lower(), j.title.lower()))


def _cut(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n - 1] + "…"


def job_block(i: int, job: Job) -> str:
    lines = [f"<b>{i}. {escape(_cut(job.company, 80))}</b>", escape(_cut(job.title, 200))]
    if job.location:
        lines.append(f"📍 {escape(_cut(job.location, 150))}")
    if job.posted:
        lines.append(f"🕒 {escape(_cut(job.posted, 40))}")
    lines.append(f'🔗 <a href="{escape(job.url, quote=True)}">{escape(_cut(job.url, 300))}</a>')
    return "\n".join(lines)


def split_blocks(header: str, blocks: list[str], limit: int = MAX_LEN) -> list[str]:
    msgs: list[str] = []
    cur = header
    for b in blocks:
        if len(cur) + 2 + len(b) > limit and cur:
            msgs.append(cur)
            cur = "(contd.)"
        cur = f"{cur}\n\n{b}" if cur else b
    if cur:
        msgs.append(cur)
    return msgs


def new_jobs_messages(jobs: list[Job]) -> list[tuple[str, list[tuple[str, str]] | None]]:
    """[(text, buttons)]: Apply buttons only when there are 5 or fewer jobs."""
    if not jobs:
        return []
    jobs = sort_jobs(jobs)
    n = len(jobs)
    header = f"🚨 <b>{n} nayi {'job' if n == 1 else 'jobs'}</b>"
    blocks = [job_block(i, j) for i, j in enumerate(jobs, 1)]
    texts = split_blocks(header, blocks)
    if n <= BUTTON_LIMIT and len(texts) == 1:
        if n == 1:
            buttons = [("Apply", jobs[0].url)]
        else:
            buttons = [(_cut(f"Apply #{i} · {j.company}", 60), j.url) for i, j in enumerate(jobs, 1)]
        return [(texts[0], buttons)]
    return [(t, None) for t in texts]


def fail_alert(company: str, fails: int, reason: str) -> str:
    return f"❌ <b>{escape(company)}</b> endpoint {fails} baar se fail: {escape(_cut(reason, 200))}"


def recovered_alert(company: str) -> str:
    return f"✅ <b>{escape(company)}</b> wapas chal gaya"


def digest(now: datetime, ok: list[str], failing: list[str], today: int, week: int) -> str:
    day = now.astimezone(IST).strftime("%d %b")
    lines = [f"📊 <b>JobPilot daily</b> ({day})",
             f"✅ {len(ok)} OK · ❌ {len(failing)} failing"]
    if failing:
        names = ", ".join(sorted(failing)[:15]) + (" …" if len(failing) > 15 else "")
        lines.append(f"Failing: {escape(names)}")
    lines.append(f"Aaj: {today} nayi jobs · Is hafte: {week}")
    return "\n".join(lines)
