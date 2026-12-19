"""JobPilot entry point: load config, run adapters, diff, notify, save state.

    python -m jobpilot.main                      # normal run
    python -m jobpilot.main --dry-run            # print messages, don't send, don't save state
    python -m jobpilot.main --dry-run --only "Mastercard,Stripe"
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .adapters import get_adapter
from .config import Target, load_filters, load_targets
from .filters import Filters
from .http import FetchError, RateLimited, make_client, paced_domain
from .models import Job
from .notify import messages
from .notify.email import Email
from .notify.telegram import Telegram
from .state import State, iso, now_utc, parse_iso

MAX_IN_FLIGHT = 15
# Companies on a shared rate-limited domain (Workday) polled at the same time. They wait
# for a slot before their COMPANY_TIMEOUT starts, and don't hold a MAX_IN_FLIGHT slot meanwhile.
PACED_IN_FLIGHT = 2
# Workday answers HTTP 429 to everyone once one runner IP has asked too much. So a full run
# polls only this many companies of a shared domain, the ones not tried for longest, and
# stops asking that domain after a few 429s. The rest wait for the next run.
PACED_PER_RUN = 15
MAX_429_PER_DOMAIN = 3
COMPANY_TIMEOUT = 120  # seconds, all requests of one company together


@dataclass
class Result:
    target: Target
    ok: bool = False
    jobs: list[Job] = field(default_factory=list)
    error: str = ""
    rate_limited: bool = False
    skipped: str = ""          # reason when not polled this run
    matching: list[Job] = field(default_factory=list)
    new: list[Job] = field(default_factory=list)
    baseline: bool = False
    fails: int = 0             # fails_in_a_row after this run (failures only)
    prev_fails: int = 0        # fails_in_a_row before this run (successes only)


def target_domain(target: Target) -> str | None:
    """The shared rate-limited domain this company is read from, if any."""
    for value in target.params.values():
        if isinstance(value, str):
            host = value.split("://")[-1].split("/")[0]
            if (d := paced_domain(host)):
                return d
    return None


def pick_for_run(targets: list[Target], state: State) -> tuple[list[Target], list[Target]]:
    """(poll now, wait for a later run): rotates the companies of each shared domain."""
    by_domain: dict[str, list[Target]] = {}
    for t in targets:
        if (d := target_domain(t)):
            by_domain.setdefault(d, []).append(t)
    later: set[str] = set()
    for group in by_domain.values():
        group.sort(key=lambda t: state.health.get(t.company, {}).get("last_try") or "")
        later |= {t.company for t in group[PACED_PER_RUN:]}
    return [t for t in targets if t.company not in later], [t for t in targets if t.company in later]


async def poll_one(client, sem: asyncio.Semaphore, target: Target,
                   domain_sems: dict[str, asyncio.Semaphore] | None = None,
                   hits_429: dict[str, int] | None = None) -> Result:
    res = Result(target=target)
    adapter = get_adapter(target)
    if adapter is None:
        res.error = "no adapter for this company"
        return res
    domain = target_domain(target)
    domain_sem = (domain_sems or {}).get(domain) if domain else None
    hits = hits_429 if hits_429 is not None else {}
    async with domain_sem or contextlib.nullcontext(), sem:
        if domain and hits.get(domain, 0) >= MAX_429_PER_DOMAIN:
            res.skipped = f"{domain} is rate limiting; next run"
            return res
        try:
            res.jobs = await asyncio.wait_for(adapter(client, target), timeout=COMPANY_TIMEOUT)
            res.ok = True
        except RateLimited as exc:
            res.error, res.rate_limited = str(exc), True
            if domain:
                hits[domain] = hits.get(domain, 0) + 1
        except FetchError as exc:
            res.error = str(exc)
        except asyncio.TimeoutError:
            res.error = f"timed out after {COMPANY_TIMEOUT}s"
        except Exception as exc:  # one broken adapter must never crash the run
            res.error = f"parse error: {type(exc).__name__}: {str(exc)[:150]}"
    return res


async def poll_all(targets: list[Target]) -> list[Result]:
    sem = asyncio.Semaphore(MAX_IN_FLIGHT)
    domain_sems: dict[str, asyncio.Semaphore] = {}
    hits_429: dict[str, int] = {}
    for t in targets:
        if (d := target_domain(t)) and d not in domain_sems:
            domain_sems[d] = asyncio.Semaphore(PACED_IN_FLIGHT)
    async with make_client() as client:
        return list(await asyncio.gather(*(poll_one(client, sem, t, domain_sems, hits_429) for t in targets)))


def select_targets(targets: list[Target], only: str | None) -> list[Target]:
    if not only:
        return targets
    wanted = {w.strip().lower() for w in only.split(",") if w.strip()}
    picked = [t for t in targets if t.company.lower() in wanted]
    missing = wanted - {t.company.lower() for t in picked}
    if missing:
        print(f"warning: unknown company in --only: {', '.join(sorted(missing))}", file=sys.stderr)
    return picked


def apply_results(results: list[Result], state: State, filters: Filters, now: datetime) -> None:
    """Filter, diff against seen.json and update seen + health in place."""
    for r in results:
        if r.skipped:
            continue
        company = r.target.company
        state.health.setdefault(company, {})["last_try"] = iso(now)
        if not r.ok:
            r.fails = state.record_fail(company, r.error, now, rate_limited=r.rate_limited)
            continue
        r.prev_fails = state.record_ok(company, len(r.jobs), now)["prev_fails"]
        uniq: dict[str, Job] = {}
        for j in r.jobs:
            if filters.matches(j):
                uniq.setdefault(j.job_id, j)
        r.matching = list(uniq.values())
        ids = list(uniq)
        if state.is_baseline(company):
            r.baseline = True
            state.touch_company(company)
            state.mark_seen(company, ids, now)
        else:
            new_ids = set(state.new_ids(company, ids))
            r.new = [j for j in r.matching if j.job_id in new_ids]
            # already-known ids get their last_seen bumped; new ids are added after sending
            state.mark_seen(company, [i for i in ids if i not in new_ids], now)
        state.prune(company, now)


def print_table(results: list[Result], out=sys.stdout) -> None:
    rows = sorted(results, key=lambda r: (r.ok, r.target.kind, r.target.company.lower()))
    w = max([len(r.target.company) for r in results] + [7])
    print(f"\n{'company':<{w}}  {'type':<15} {'status':<7} {'returned':>8} {'matching':>8} {'new':>4}  note", file=out)
    print("-" * (w + 60), file=out)
    for r in rows:
        status = "SKIP" if r.skipped else ("OK" if r.ok else "FAIL")
        note = r.skipped or r.error or ("baseline (no alerts)" if r.baseline else "")
        print(f"{r.target.company:<{w}}  {r.target.kind:<15} {status:<7} {len(r.jobs):>8} "
              f"{len(r.matching):>8} {len(r.new):>4}  {note}", file=out)
    ok = sum(1 for r in results if r.ok)
    fail = sum(1 for r in results if not r.ok and not r.skipped)
    print(f"\n{ok} OK, {fail} failing, {sum(1 for r in results if r.skipped)} skipped, "
          f"{sum(len(r.new) for r in results)} new matching jobs", file=out)


def print_samples(results: list[Result], per_company: int = 8, out=sys.stdout) -> None:
    """Debug view for `--dry-run --only X`: what the source returned, and what the filters kept."""
    for r in results:
        kept = {j.job_id for j in r.matching}
        print(f"\n[{r.target.company}] {len(r.jobs)} returned, {len(kept)} matching", file=out)
        for j in sorted(r.jobs, key=lambda j: j.job_id not in kept)[:per_company]:
            mark = "+" if j.job_id in kept else "-"
            print(f"  {mark} {j.title} | {j.location or '(no location)'} | {j.posted} | {j.url}", file=out)


def write_step_summary(results: list[Result], new_count: int) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not path:
        return
    lines = [f"### JobPilot: {new_count} new jobs", "",
             "| company | status | returned | matching | new | note |", "|---|---|---:|---:|---:|---|"]
    for r in sorted(results, key=lambda r: (r.ok, r.target.company.lower())):
        status = "SKIP" if r.skipped else ("OK" if r.ok else "FAIL")
        note = (r.skipped or r.error or ("baseline" if r.baseline else "")).replace("|", "/")
        lines.append(f"| {r.target.company} | {status} | {len(r.jobs)} | {len(r.matching)} | {len(r.new)} | {note} |")
    with open(path, "a") as fh:
        fh.write("\n".join(lines) + "\n")


def write_output(name: str, value) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a") as fh:
            fh.write(f"{name}={value}\n")


def _stale(state: State, company: str, now: datetime) -> bool:
    """True when the last good poll is more than a day old. Never polled OK yet: not stale."""
    last = parse_iso(state.health.get(company, {}).get("last_ok"))
    return last is not None and now - last > timedelta(days=1)


def health_alerts(results: list[Result], state: State, now: datetime | None = None) -> list[tuple[str, int, str]]:
    """[(company, new_alert_level, text)].

    Alert once when a company reaches 3 fails in a row, again at 12, and once when it
    recovers. `alerted` in health.json remembers what was sent, so a failed send is
    retried next run instead of being lost.
    """
    out = []
    now = now or now_utc()
    for r in results:
        if r.skipped:
            continue
        company = r.target.company
        alerted = int(state.health.get(company, {}).get("alerted") or 0)
        if r.ok:
            if alerted:
                out.append((company, 0, messages.recovered_alert(company)))
        elif r.rate_limited and target_domain(r.target) and not _stale(state, company, now):
            continue   # a shared-domain 429 is not a broken endpoint; it shows in the digest
        elif r.fails >= 12 and alerted < 12:
            out.append((company, 12, messages.fail_alert(company, r.fails, r.error)))
        elif r.fails >= 3 and alerted < 3:
            out.append((company, 3, messages.fail_alert(company, r.fails, r.error)))
    return out


def set_alert_level(state: State, company: str, level: int) -> None:
    h = state.health.setdefault(company, {})
    if level:
        h["alerted"] = level
    else:
        h.pop("alerted", None)


async def deliver(channels: list, what: str, send) -> bool:
    """Send through every channel; delivered if at least one channel succeeded."""
    ok = False
    for ch in channels:
        if await send(ch):
            ok = True
        else:
            print(f"{ch.name}: {what} not delivered")
    return ok


async def notify(channels: list, results: list[Result], state: State, targets: list[Target],
                 now: datetime, full_run: bool) -> int:
    """Send new jobs, health alerts and the daily digest to every channel (Telegram, email).

    Returns the number of jobs sent. Something counts as delivered when at least one
    channel accepted it; if every channel fails it is retried next run.
    """
    new_jobs = [j for r in results for j in r.new]
    sent_jobs = 0
    async with make_client() as client:
        if new_jobs:
            if await deliver(channels, "new jobs", lambda ch: ch.send_jobs(client, new_jobs)):
                sent_jobs = len(new_jobs)
                for r in results:
                    if r.new:
                        state.mark_seen(r.target.company, [j.job_id for j in r.new], now)
                state.add_new_count(sent_jobs, now)
            else:
                print("new jobs were not delivered; they will be sent again next run")

        alerts = health_alerts(results, state, now)
        if alerts:
            texts = [a[2] for a in alerts]
            if await deliver(channels, "alerts", lambda ch: ch.send_alerts(client, texts)):
                for company, level, _ in alerts:
                    set_alert_level(state, company, level)

        if full_run and state.digest_due(now):
            names = {t.company for t in targets}
            ok_names = [c for c in names if state.health.get(c, {}).get("last_status") == "OK"]
            failing = [c for c in names if state.health.get(c, {}).get("last_status") == "FAIL"]
            text = messages.digest(now, ok_names, failing, state.new_today(now), state.new_last_7_days(now))
            if await deliver(channels, "digest", lambda ch: ch.send_digest(client, text)):
                state.mark_digest_sent(now)
    return sent_jobs


async def run(args) -> int:
    now = now_utc()
    tg = Telegram.from_env(dry_run=args.dry_run)
    mail = Email.from_env(dry_run=args.dry_run)
    if args.dry_run:
        channels = [tg] + ([mail] if mail.configured else [])
    else:
        channels = [ch for ch in (tg, mail) if ch.configured]
        if not channels:
            print("error: set TELEGRAM_BOT_TOKEN + TELEGRAM_CHAT_ID and/or SMTP_USER + SMTP_PASSWORD "
                  "(or use --dry-run)", file=sys.stderr)
            return 2
    print("notify via: " + ", ".join(ch.name for ch in channels))
    filters = Filters(load_filters())
    state = State()
    enabled = [t for t in load_targets() if not t.disabled]
    targets = select_targets(enabled, args.only)

    to_poll, results = [], []
    for t in targets:
        if state.in_cooldown(t.company, now):
            results.append(Result(target=t, skipped="429 cooldown (1h)"))
        else:
            to_poll.append(t)
    if not args.only:
        to_poll, later = pick_for_run(to_poll, state)
        results += [Result(target=t, skipped="waiting its turn (shared rate limit)") for t in later]
    results += await poll_all(to_poll)
    apply_results(results, state, filters, now)

    sent = await notify(channels, results, state, enabled, now, full_run=not args.only)

    print_table(results)
    if args.dry_run and args.only:
        print_samples(results)
    write_step_summary(results, sent)
    write_output("new_jobs", sent)
    if args.dry_run and not args.save_state:
        print("\n(dry run: state not saved)")
    else:
        state.save()
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="jobpilot")
    p.add_argument("--dry-run", action="store_true", help="print messages instead of sending; don't save state")
    p.add_argument("--only", default=os.environ.get("JOBPILOT_ONLY") or None,
                   help="comma-separated company names to poll (exact, case-insensitive)")
    p.add_argument("--save-state", action="store_true", help="save state even in --dry-run")
    args = p.parse_args(argv)
    return asyncio.run(run(args))


if __name__ == "__main__":
    sys.exit(main())
