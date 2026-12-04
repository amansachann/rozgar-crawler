"""JobPilot entry point: load config, run adapters, diff, notify, save state.

    python -m jobpilot.main                      # normal run
    python -m jobpilot.main --dry-run            # print messages, don't send, don't save state
    python -m jobpilot.main --dry-run --only "Mastercard,Stripe"
"""
from __future__ import annotations

import argparse
import asyncio
import os
import sys
from dataclasses import dataclass, field
from datetime import datetime

from .adapters import get_adapter
from .config import Target, load_filters, load_targets
from .filters import Filters
from .http import FetchError, RateLimited, make_client
from .models import Job
from .state import State, now_utc

MAX_IN_FLIGHT = 15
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


async def poll_one(client, sem: asyncio.Semaphore, target: Target) -> Result:
    res = Result(target=target)
    adapter = get_adapter(target)
    if adapter is None:
        res.error = "no adapter for this company"
        return res
    async with sem:
        try:
            res.jobs = await asyncio.wait_for(adapter(client, target), timeout=COMPANY_TIMEOUT)
            res.ok = True
        except RateLimited as exc:
            res.error, res.rate_limited = str(exc), True
        except FetchError as exc:
            res.error = str(exc)
        except asyncio.TimeoutError:
            res.error = f"timed out after {COMPANY_TIMEOUT}s"
        except Exception as exc:  # one broken adapter must never crash the run
            res.error = f"parse error: {type(exc).__name__}: {str(exc)[:150]}"
    return res


async def poll_all(targets: list[Target]) -> list[Result]:
    sem = asyncio.Semaphore(MAX_IN_FLIGHT)
    async with make_client() as client:
        return list(await asyncio.gather(*(poll_one(client, sem, t) for t in targets)))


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


async def run(args) -> int:
    now = now_utc()
    filters = Filters(load_filters())
    state = State()
    all_targets = load_targets()
    targets = select_targets([t for t in all_targets if not t.disabled], args.only)

    to_poll, results = [], []
    for t in targets:
        if state.in_cooldown(t.company, now):
            results.append(Result(target=t, skipped="429 cooldown (1h)"))
        else:
            to_poll.append(t)
    results += await poll_all(to_poll)
    apply_results(results, state, filters, now)

    new_jobs = [j for r in results for j in r.new]
    for j in new_jobs:
        print(f"NEW  {j.company} | {j.title} | {j.location} | {j.posted} | {j.url}")
    for r in results:
        if r.new:
            state.mark_seen(r.target.company, [j.job_id for j in r.new], now)
    state.add_new_count(len(new_jobs), now)

    print_table(results)
    write_step_summary(results, len(new_jobs))
    write_output("new_jobs", len(new_jobs))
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
