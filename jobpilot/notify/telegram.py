"""Telegram Bot API sender (sendMessage, HTML parse mode).

The bot token is part of the request URL, so error text from httpx is never
printed as-is: everything goes through _redact().
"""
from __future__ import annotations

import asyncio
import os

import httpx

from . import messages

API = "https://api.telegram.org/bot{token}/sendMessage"


class Telegram:
    name = "telegram"

    def __init__(self, token: str | None, chat_id: str | None, dry_run: bool = False):
        self.token = token or ""
        self.chat_id = chat_id or ""
        self.dry_run = dry_run

    @classmethod
    def from_env(cls, dry_run: bool) -> "Telegram":
        return cls(os.environ.get("TELEGRAM_BOT_TOKEN"), os.environ.get("TELEGRAM_CHAT_ID"), dry_run)

    @property
    def configured(self) -> bool:
        return bool(self.token and self.chat_id)

    def _redact(self, text: str) -> str:
        return text.replace(self.token, "***") if self.token else text

    async def send(self, client: httpx.AsyncClient, text: str, buttons: list[tuple[str, str]] | None = None) -> bool:
        """Send one message. buttons = [(label, url)], one per row. Returns True on success."""
        if self.dry_run:
            print("----- telegram (dry run) -----")
            print(text)
            for label, url in buttons or []:
                print(f"  [{label}] -> {url}")
            return True
        if not self.configured:
            print("telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set; message not sent")
            return False
        payload: dict = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": "HTML",
            "link_preview_options": {"is_disabled": True},
        }
        if buttons:
            payload["reply_markup"] = {"inline_keyboard": [[{"text": l, "url": u}] for l, u in buttons]}
        for attempt in range(3):
            try:
                resp = await client.post(API.format(token=self.token), json=payload, timeout=20)
            except httpx.HTTPError as exc:
                print(f"telegram: network error {type(exc).__name__}")
                await asyncio.sleep(2)
                continue
            if resp.status_code == 200:
                return True
            desc = ""
            try:
                body = resp.json()
                desc = str(body.get("description", ""))
                retry_after = int((body.get("parameters") or {}).get("retry_after") or 0)
            except ValueError:
                retry_after = 0
            if resp.status_code == 429 and retry_after:
                await asyncio.sleep(min(retry_after, 30))
                continue
            if resp.status_code == 400 and "reply_markup" in payload:
                # e.g. a job URL Telegram does not accept as a button: send without buttons
                payload.pop("reply_markup")
                continue
            print(f"telegram: HTTP {resp.status_code} {self._redact(desc)[:200]}")
            if resp.status_code < 500:
                return False
            await asyncio.sleep(2)
        return False

    # ---- channel interface (same as Email) ----

    async def send_jobs(self, client: httpx.AsyncClient, jobs) -> bool:
        ok = True
        for text, buttons in messages.new_jobs_messages(jobs):
            ok = await self.send(client, text, buttons) and ok
        return ok

    async def send_alerts(self, client: httpx.AsyncClient, alert_texts: list[str]) -> bool:
        results = [await self.send(client, t) for t in messages.split_blocks("", alert_texts)]
        return all(results)

    async def send_digest(self, client: httpx.AsyncClient, digest_text: str) -> bool:
        return await self.send(client, digest_text)
