import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest
import respx

from jobpilot.config import Target
from jobpilot.main import Result, health_alerts, notify, set_alert_level
from jobpilot.models import Job
from jobpilot.notify import messages
from jobpilot.notify.telegram import Telegram
from jobpilot.state import State

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)   # 15:30 IST
TOKEN = "123456:SECRET-token"
SEND = f"https://api.telegram.org/bot{TOKEN}/sendMessage"


def job(i, company="Acme", loc="Bengaluru", title="Software Engineer II"):
    return Job(company=company, job_id=str(i), title=title, location=loc, posted="Posted Today",
               url=f"https://jobs.example.com/{i}?a=1&b=2")


# ---------------- message formatting ----------------
def test_pune_hyderabad_first():
    jobs = [job(1, "A", "Bengaluru"), job(2, "B", "Hyderabad"), job(3, "C", "Mumbai"), job(4, "D", "Pune, India")]
    assert [j.company for j in messages.sort_jobs(jobs)] == ["B", "D", "A", "C"]


def test_small_batch_has_apply_buttons_and_escapes_html():
    [(text, buttons)] = messages.new_jobs_messages([job(1, title="SDE <Backend> & Java")])
    assert text.startswith("🚨 <b>1 nayi job</b>")
    assert "SDE &lt;Backend&gt; &amp; Java" in text
    assert 'href="https://jobs.example.com/1?a=1&amp;b=2"' in text
    assert buttons == [("Apply", "https://jobs.example.com/1?a=1&b=2")]

    msgs = messages.new_jobs_messages([job(i) for i in range(5)])
    assert len(msgs) == 1 and len(msgs[0][1]) == 5 and msgs[0][1][0][0].startswith("Apply #1")


def test_big_batch_plain_links_and_split_under_4000():
    jobs = [job(i, title="Senior Software Engineer " + "x" * 150) for i in range(60)]
    msgs = messages.new_jobs_messages(jobs)
    assert len(msgs) > 1
    assert all(b is None for _, b in msgs)
    assert all(len(t) < 4000 for t, _ in msgs)
    assert msgs[0][0].startswith("🚨 <b>60 nayi jobs</b>")
    assert sum(t.count("🔗") for t, _ in msgs) == 60


def test_digest_text():
    t = messages.digest(NOW, ["A", "B"], ["C"], today=3, week=17)
    assert "2 OK" in t and "1 failing" in t and "Failing: C" in t and "Aaj: 3" in t and "Is hafte: 17" in t


# ---------------- telegram sender ----------------
@respx.mock
async def test_telegram_payload():
    route = respx.post(SEND).mock(return_value=httpx.Response(200, json={"ok": True}))
    tg = Telegram(TOKEN, "42")
    async with httpx.AsyncClient() as c:
        assert await tg.send(c, "<b>hi</b>", [("Apply", "https://x.com/1")])
    body = json.loads(route.calls[0].request.content)
    assert body["chat_id"] == "42" and body["parse_mode"] == "HTML"
    assert body["reply_markup"] == {"inline_keyboard": [[{"text": "Apply", "url": "https://x.com/1"}]]}


@respx.mock
async def test_telegram_drops_buttons_on_400_and_never_prints_token(capsys):
    route = respx.post(SEND).mock(side_effect=[
        httpx.Response(400, json={"ok": False, "description": "Bad Request: BUTTON_URL_INVALID"}),
        httpx.Response(200, json={"ok": True})])
    tg = Telegram(TOKEN, "42")
    async with httpx.AsyncClient() as c:
        assert await tg.send(c, "x", [("Apply", "https://x.com/1")])
    assert "reply_markup" not in json.loads(route.calls[1].request.content)

    respx.post(SEND).mock(return_value=httpx.Response(401, json={"ok": False, "description": f"Unauthorized {TOKEN}"}))
    async with httpx.AsyncClient() as c:
        assert not await tg.send(c, "x")
    out = capsys.readouterr().out
    assert TOKEN not in out and "HTTP 401" in out


async def test_dry_run_prints(capsys):
    async with httpx.AsyncClient() as c:
        assert await Telegram(None, None, dry_run=True).send(c, "hello", [("Apply", "https://x")])
    assert "hello" in capsys.readouterr().out


# ---------------- health alerts ----------------
def fail(company, fails, err="HTTP 500"):
    return Result(target=Target(company, "greenhouse"), ok=False, error=err, fails=fails)


def ok(company):
    return Result(target=Target(company, "greenhouse"), ok=True)


def test_alert_at_3_and_12_only(tmp_path):
    st = State(tmp_path)
    levels = []
    for n in range(1, 15):
        alerts = health_alerts([fail("Acme", n)], st)
        for company, level, text in alerts:
            assert "Acme" in text and f"{n} baar se fail" in text and "HTTP 500" in text
            set_alert_level(st, company, level)
            levels.append(n)
    assert levels == [3, 12]

    [(c, level, text)] = health_alerts([ok("Acme")], st)
    assert level == 0 and "wapas chal gaya" in text
    set_alert_level(st, c, level)
    assert health_alerts([ok("Acme")], st) == []


def test_no_recovery_message_without_alert(tmp_path):
    st = State(tmp_path)
    assert health_alerts([fail("Acme", 2)], st) == []
    assert health_alerts([ok("Acme")], st) == []


# ---------------- notify() ----------------
class FakeTG:
    def __init__(self, ok=True):
        self.sent, self.ok = [], ok

    async def send(self, client, text, buttons=None):
        self.sent.append((text, buttons))
        return self.ok


async def test_notify_marks_seen_only_after_delivery(tmp_path):
    st = State(tmp_path)
    st.seen["Acme"] = {}
    r = Result(target=Target("Acme", "greenhouse"), ok=True, new=[job(7)])
    tg = FakeTG(ok=False)
    assert await notify(tg, [r], st, [], NOW, full_run=False) == 0
    assert "7" not in st.seen["Acme"]

    tg = FakeTG(ok=True)
    assert await notify(tg, [r], st, [], NOW, full_run=False) == 1
    assert "7" in st.seen["Acme"] and st.new_today(NOW) == 1


async def test_nothing_new_nothing_broken_sends_nothing(tmp_path):
    st = State(tmp_path)
    tg = FakeTG()
    await notify(tg, [ok("Acme")], st, [], NOW, full_run=True)   # 15:30 IST: no digest yet
    assert tg.sent == []


async def test_digest_once_per_day_after_21_ist(tmp_path):
    st = State(tmp_path)
    st.health = {"A": {"last_status": "OK"}, "B": {"last_status": "FAIL"}}
    targets = [Target("A", "greenhouse"), Target("B", "greenhouse")]
    evening = datetime(2026, 12, 4, 15, 35, tzinfo=timezone.utc)   # 21:05 IST
    tg = FakeTG()
    await notify(tg, [], st, targets, evening, full_run=True)
    await notify(tg, [], st, targets, evening + timedelta(minutes=15), full_run=True)
    assert len(tg.sent) == 1 and "1 OK" in tg.sent[0][0] and "Failing: B" in tg.sent[0][0]
    await notify(tg, [], st, targets, evening + timedelta(days=1), full_run=True)
    assert len(tg.sent) == 2
