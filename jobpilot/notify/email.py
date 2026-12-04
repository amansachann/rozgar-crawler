"""Email channel over SMTP (stdlib smtplib; free with a Gmail App Password or any SMTP server).

Env (all optional; email is off unless SMTP_USER and SMTP_PASSWORD are set):
    SMTP_HOST      default smtp.gmail.com
    SMTP_PORT      default 465 (SSL). Use 587 for STARTTLS.
    SMTP_USER      login, also the From address
    SMTP_PASSWORD  password / Gmail App Password
    EMAIL_TO       recipient(s), comma-separated; default SMTP_USER
"""
from __future__ import annotations

import asyncio
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from html import escape

from ..models import Job
from . import messages

TIMEOUT = 30


def _plain(html_text: str) -> str:
    text = re.sub(r"<[^>]+>", "", html_text)
    return (text.replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"')
            .replace("&#x27;", "'").replace("&amp;", "&"))


def jobs_html(jobs: list[Job]) -> str:
    rows = []
    for i, j in enumerate(messages.sort_jobs(jobs), 1):
        rows.append(
            "<tr>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #ddd'>{i}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #ddd'><b>{escape(j.company)}</b></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #ddd'>"
            f"<a href=\"{escape(j.url, quote=True)}\">{escape(j.title)}</a></td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #ddd'>{escape(j.location)}</td>"
            f"<td style='padding:6px 8px;border-bottom:1px solid #ddd'>{escape(j.posted)}</td>"
            "</tr>")
    head = "".join(f"<th style='text-align:left;padding:6px 8px;border-bottom:2px solid #333'>{h}</th>"
                   for h in ("#", "Company", "Title", "Location", "Posted"))
    return (f"<p><b>🚨 {len(jobs)} nayi {'job' if len(jobs) == 1 else 'jobs'}</b> (Pune and Hyderabad first)</p>"
            f"<table style='border-collapse:collapse;font-family:sans-serif;font-size:14px'>"
            f"<tr>{head}</tr>{''.join(rows)}</table>")


def jobs_text(jobs: list[Job]) -> str:
    lines = [f"{len(jobs)} nayi jobs", ""]
    for i, j in enumerate(messages.sort_jobs(jobs), 1):
        lines += [f"{i}. {j.company}: {j.title}", f"   {j.location} | {j.posted}".rstrip(" |"), f"   {j.url}", ""]
    return "\n".join(lines)


def jobs_subject(jobs: list[Job]) -> str:
    companies = list(dict.fromkeys(j.company for j in messages.sort_jobs(jobs)))
    names = ", ".join(companies[:4]) + (f" +{len(companies) - 4}" if len(companies) > 4 else "")
    return f"🚨 {len(jobs)} nayi {'job' if len(jobs) == 1 else 'jobs'}: {names}"


class Email:
    name = "email"

    def __init__(self, host: str, port: int, user: str, password: str, to: list[str], dry_run: bool = False):
        self.host, self.port, self.user, self.password, self.to = host, port, user, password, to
        self.dry_run = dry_run

    @classmethod
    def from_env(cls, dry_run: bool) -> "Email":
        user = os.environ.get("SMTP_USER", "").strip()
        to = [a.strip() for a in (os.environ.get("EMAIL_TO") or user).split(",") if a.strip()]
        return cls(host=os.environ.get("SMTP_HOST", "").strip() or "smtp.gmail.com",
                   port=int(os.environ.get("SMTP_PORT", "").strip() or 465),
                   user=user, password=os.environ.get("SMTP_PASSWORD", ""), to=to, dry_run=dry_run)

    @property
    def configured(self) -> bool:
        return bool(self.user and self.password and self.to)

    def _build(self, subject: str, text: str, html_body: str) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"JobPilot <{self.user}>"
        msg["To"] = ", ".join(self.to)
        msg.set_content(text)
        msg.add_alternative(f"<html><body>{html_body}</body></html>", subtype="html")
        return msg

    def _deliver(self, msg: EmailMessage) -> None:
        ctx = ssl.create_default_context()
        if self.port == 465:
            with smtplib.SMTP_SSL(self.host, self.port, timeout=TIMEOUT, context=ctx) as s:
                s.login(self.user, self.password)
                s.send_message(msg)
        else:
            with smtplib.SMTP(self.host, self.port, timeout=TIMEOUT) as s:
                s.starttls(context=ctx)
                s.login(self.user, self.password)
                s.send_message(msg)

    async def send(self, subject: str, text: str, html_body: str) -> bool:
        if self.dry_run:
            print(f"----- email (dry run) -----\nSubject: {subject}\n{text}")
            return True
        if not self.configured:
            return False
        try:
            await asyncio.to_thread(self._deliver, self._build(subject, text, html_body))
            return True
        except (smtplib.SMTPException, OSError) as exc:
            # never print the exception text blindly: keep it to the type and SMTP code
            code = getattr(exc, "smtp_code", "")
            print(f"email: send failed ({type(exc).__name__} {code})".rstrip())
            return False

    # ---- channel interface (same as Telegram) ----
    async def send_jobs(self, client, jobs: list[Job]) -> bool:
        return await self.send(jobs_subject(jobs), jobs_text(jobs), jobs_html(jobs))

    async def send_alerts(self, client, alert_texts: list[str]) -> bool:
        first = _plain(alert_texts[0])
        subject = f"JobPilot: {first}" if len(alert_texts) == 1 else f"JobPilot: {len(alert_texts)} endpoint alerts"
        return await self.send(subject, "\n".join(_plain(t) for t in alert_texts),
                               "<br>".join(alert_texts))

    async def send_digest(self, client, digest_text: str) -> bool:
        subject = _plain(digest_text.splitlines()[0])
        return await self.send(subject, _plain(digest_text), digest_text.replace("\n", "<br>"))
