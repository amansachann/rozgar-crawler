from datetime import datetime, timedelta, timezone

from jobpilot.config import Target
from jobpilot.main import Result, apply_results
from jobpilot.models import Job
from jobpilot.state import State

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


def job(i, title="Software Engineer II", loc="Pune"):
    return Job(company="Acme", job_id=str(i), title=title, location=loc, url=f"https://x/{i}")


def res(jobs, ok=True, error=""):
    return Result(target=Target("Acme", "greenhouse"), ok=ok, jobs=jobs, error=error)


def test_baseline_then_new(tmp_path, filters):
    st = State(tmp_path)
    r = res([job(1), job(2), job(3, title="Engineering Manager")])
    apply_results([r], st, filters, NOW)
    assert r.baseline and r.new == []
    assert set(st.seen["Acme"]) == {"1", "2"}       # only matching jobs stored

    r2 = res([job(1), job(2), job(4)])
    apply_results([r2], st, filters, NOW)
    assert [j.job_id for j in r2.new] == ["4"]
    assert "4" not in st.seen["Acme"]               # added only after notifying


def test_failure_does_not_create_baseline(tmp_path, filters):
    st = State(tmp_path)
    r = res([], ok=False, error="HTTP 500")
    apply_results([r], st, filters, NOW)
    assert "Acme" not in st.seen
    assert st.health["Acme"]["fails_in_a_row"] == 1 and st.health["Acme"]["last_status"] == "FAIL"


def test_prune_after_60_days(tmp_path, filters):
    st = State(tmp_path)
    st.seen["Acme"] = {"old": {"first_seen": "2026-08-01T00:00:00Z", "last_seen": "2026-09-01"},
                       "recent": {"first_seen": "2026-11-01T00:00:00Z", "last_seen": "2026-11-20"}}
    apply_results([res([job(1)])], st, filters, NOW)
    assert "old" not in st.seen["Acme"] and "recent" in st.seen["Acme"]


def test_rate_limit_cooldown(tmp_path):
    st = State(tmp_path)
    st.record_fail("Acme", "HTTP 429", NOW, rate_limited=True)
    assert st.in_cooldown("Acme", NOW + timedelta(minutes=59))
    assert not st.in_cooldown("Acme", NOW + timedelta(minutes=61))


def test_health_ok_resets(tmp_path):
    st = State(tmp_path)
    for _ in range(3):
        st.record_fail("Acme", "boom", NOW)
    assert st.record_ok("Acme", 12, NOW)["prev_fails"] == 3
    h = st.health["Acme"]
    assert h["fails_in_a_row"] == 0 and h["last_status"] == "OK" and h["jobs_returned"] == 12


def test_save_and_reload(tmp_path):
    st = State(tmp_path)
    st.mark_seen("Acme", ["1"], NOW)
    st.add_new_count(3, NOW)
    st.save()
    st2 = State(tmp_path)
    assert "1" in st2.seen["Acme"] and st2.new_today(NOW) == 3
